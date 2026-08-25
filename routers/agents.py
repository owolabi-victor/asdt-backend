"""
Multi-agent coordination endpoints.

Exposes the Contract Net Protocol: a task is announced to the agent pool, each
agent bids according to how well it can serve it, the best bid wins, and the
winner executes. Bids, the award and the result are all returned so the
reasoning is inspectable rather than a black box.

The agents themselves already existed; they were simply never reachable - no
router imported them, so the coordination layer could not be invoked.
"""

import logging
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from agents.farmer_agent import FarmerAgent
from agents.soil_agent import SoilAgent
from agents.weather_agent import WeatherAgent
from coordination.contract_net import ContractNetCoordinator
from database.connection import get_db

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/agents", tags=["agents"])


def _build_coordinator() -> ContractNetCoordinator:
    """A fresh pool per request: agents carry reliability state we do not want
    shared across unrelated clusters within one process."""
    return ContractNetCoordinator(agents=[SoilAgent(), WeatherAgent(), FarmerAgent()])


@router.get("/status")
async def agent_status() -> Dict[str, Any]:
    """List the agent pool and each agent's current reliability score."""
    coordinator = _build_coordinator()
    return {
        # coordinator.agents is a {name: agent} dict, so iterate .values()
        "agents": [
            {"name": a.name, "reliability": a.get_current_reliability()}
            for a in coordinator.agents.values()
        ],
        "protocol": "contract-net",
    }


@router.post("/cycle/{cluster_id}")
async def run_agent_cycle(
    cluster_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """
    Run one contract-net cycle for a cluster.

    Returns every bid received, which agent won and why, and the result it
    produced - the audit trail an autonomous decision needs.
    """
    coordinator = _build_coordinator()
    task_context = {"cluster_id": cluster_id, "timestamp": datetime.utcnow()}

    try:
        bids = await coordinator.announce_task(task_context)
    except Exception as exc:
        logger.error(f"[agents] announcement failed for {cluster_id}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent announcement failed: {exc}",
        )

    if not bids:
        # Not an error: agents decline when they have nothing useful to offer,
        # e.g. no sensor data for the cluster at all.
        return {
            "clusterID": cluster_id,
            "bids": [],
            "winner": None,
            "result": None,
            "note": "no agent bid on this task",
        }

    winning = coordinator.award_contract(bids)
    result: Optional[Any] = None
    if winning is not None:
        try:
            result = await coordinator.execute_contract(winning)
        except Exception as exc:
            logger.error(f"[agents] execution failed for {cluster_id}: {exc}")

    return {
        "clusterID": cluster_id,
        # Field names come from the Bid dataclass in agents/base_agent.py.
        "bids": [
            {
                "agent": b.agent_name,
                "bidValue": b.bid_value,
                "reliability": b.reliability_score,
                "recommendation": b.recommendation,
                "metadata": b.metadata,
            }
            for b in bids.values()
        ],
        "winner": winning.agent_name if winning else None,
        "winningBidValue": winning.bid_value if winning else None,
        "result": {
            "success": result.success,
            "agent": result.agent_name,
            "output": result.output,
            "error": result.error,
            "executionTimeMs": result.execution_time_ms,
        } if result is not None else None,
    }
