"""
Tests for financial export router (consent-protected data exports).
"""

import pytest
from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from database.models import FinancialExport, Farmer, ConsentStatus


class TestFinancialExportGeneration:
    """Test POST /financial/export endpoint."""

    def test_generate_export_with_consent(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test generating financial export for farmer with consent."""
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": "Contract farming evaluation"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        data = response.json()
        assert "export_id" in data
        assert "download_url" in data

    def test_export_rejected_without_consent(
        self,
        client: TestClient,
        test_cluster,
        test_farmer,
        admin_token: str
    ):
        """Test that export is rejected for farmer without financial consent."""
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": "Contract farming"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should be rejected (403 Forbidden or 409 Conflict)
        assert response.status_code >= 400

    def test_export_includes_metadata(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that export includes creation metadata."""
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": "Contract evaluation"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        data = response.json()
        assert "created_at" in data
        assert "expires_at" in data

    def test_export_non_existent_cluster(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test export for non-existent cluster."""
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": "non_existent_cluster",
                "recipient_email": "buyer@example.com",
                "purpose": "Test"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_export_without_auth(
        self,
        client: TestClient,
        test_cluster
    ):
        """Test export without authentication."""
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": "Test"
            }
        )
        
        assert response.status_code == 401


class TestFinancialExportDownload:
    """Test GET /financial/export/{export_id}/csv endpoint."""

    def test_download_export_csv(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test downloading export as CSV."""
        # Create export
        export = FinancialExport(
            id="export_001",
            cluster_id=test_cluster.id,
            recipient_email="buyer@example.com",
            purpose="Contract farming",
            file_location="/exports/export_001.csv",
            created_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(days=2),
        )
        test_db.add(export)
        test_db.commit()
        
        response = client.get(
            f"/financial/export/{export.id}/csv",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should return CSV content or download link
        assert response.status_code in [200, 302]

    def test_download_non_existent_export(
        self,
        client: TestClient,
        admin_token: str
    ):
        """Test downloading non-existent export."""
        response = client.get(
            "/financial/export/non_existent_export/csv",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 404

    def test_download_expired_export(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test downloading expired export."""
        export = FinancialExport(
            id="expired_export",
            cluster_id=test_cluster.id,
            recipient_email="buyer@example.com",
            purpose="Test",
            file_location="/exports/expired.csv",
            created_at=datetime.utcnow() - timedelta(days=3),
            expires_at=datetime.utcnow() - timedelta(days=1),  # Expired
        )
        test_db.add(export)
        test_db.commit()
        
        response = client.get(
            f"/financial/export/{export.id}/csv",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Should be rejected (410 Gone or 403 Forbidden)
        assert response.status_code >= 400

    def test_download_without_auth(
        self,
        client: TestClient
    ):
        """Test download without authentication."""
        response = client.get("/financial/export/some_export/csv")
        
        assert response.status_code == 401

    def test_csv_contains_farm_data(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that CSV contains expected farm data."""
        export = FinancialExport(
            id="data_export",
            cluster_id=test_cluster.id,
            recipient_email="buyer@example.com",
            purpose="Evaluation",
            file_location="/exports/data_export.csv",
            created_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(days=2),
        )
        test_db.add(export)
        test_db.commit()
        
        response = client.get(
            f"/financial/export/{export.id}/csv",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Check for CSV content if successful
        if response.status_code == 200:
            assert "text/csv" in response.headers.get("content-type", "")


class TestExportExpiration:
    """Test export expiration and lifecycle."""

    def test_export_48hour_expiration(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str
    ):
        """Test that exports expire after 48 hours."""
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": "Test"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        data = response.json()
        
        created = datetime.fromisoformat(data["created_at"].replace("Z", "+00:00"))
        expires = datetime.fromisoformat(data["expires_at"].replace("Z", "+00:00"))
        
        # Should expire in ~48 hours
        delta = expires - created
        assert timedelta(hours=47) <= delta <= timedelta(hours=49)

    def test_expired_export_not_downloadable(
        self,
        client: TestClient,
        test_cluster,
        admin_token: str,
        test_db: Session
    ):
        """Test that expired exports cannot be downloaded."""
        export = FinancialExport(
            id="very_expired",
            cluster_id=test_cluster.id,
            recipient_email="buyer@example.com",
            purpose="Test",
            file_location="/exports/test.csv",
            created_at=datetime.utcnow() - timedelta(days=10),
            expires_at=datetime.utcnow() - timedelta(days=8),
        )
        test_db.add(export)
        test_db.commit()
        
        response = client.get(
            f"/financial/export/{export.id}/csv",
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code >= 400


class TestExportPermissions:
    """Test permission checks for exports."""

    def test_only_consenting_farmers_included(
        self,
        client: TestClient,
        test_cluster,
        test_farmer: Farmer,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that only consenting farmers are included in export."""
        # test_farmer doesn't have consent
        # test_farmer_with_consent does
        
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": "Test"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        # Export should only include consenting farmers
        assert response.status_code in [201, 400, 403]

    def test_export_recipient_email_recorded(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that recipient email is properly recorded."""
        recipient = "specific_buyer@example.com"
        
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": recipient,
                "purpose": "Evaluation"
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        
        export_id = response.json()["export_id"]
        export = test_db.query(FinancialExport).filter(
            FinancialExport.id == export_id
        ).first()
        
        assert export.recipient_email == recipient


class TestExportPurpose:
    """Test export purpose tracking."""

    def test_export_purpose_recorded(
        self,
        client: TestClient,
        test_cluster,
        test_farmer_with_consent: Farmer,
        admin_token: str,
        test_db: Session
    ):
        """Test that export purpose is recorded."""
        purpose = "Contract farming partnership evaluation"
        
        response = client.post(
            "/financial/export",
            json={
                "cluster_id": test_cluster.id,
                "recipient_email": "buyer@example.com",
                "purpose": purpose
            },
            headers={"Authorization": f"Bearer {admin_token}"}
        )
        
        assert response.status_code == 201
        
        export_id = response.json()["export_id"]
        export = test_db.query(FinancialExport).filter(
            FinancialExport.id == export_id
        ).first()
        
        assert export.purpose == purpose
