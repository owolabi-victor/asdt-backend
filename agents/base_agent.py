"""
Base agent class for contract-net based multi-agent coordination
All agents inherit from this and implement prepare_bid and execute_action
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


@dataclass
class Bid:
    """
    Represents an agent's bid in contract-net protocol
    
    Attributes:
    - agent_name: identifier for the bidding agent
    - bid_value: score (0-1, higher is better) indicating confidence/quality
    - recommendation: the proposed action/recommendation
    - metadata: agent-specific data for execution
    - timestamp: when bid was prepared
    - reliability_score: exponential moving average of past bid quality (0-1)
    """
    agent_name: str
    bid_value: float
    recommendation: Dict[str, Any]
    metadata: Dict[str, Any]
    timestamp: datetime
    reliability_score: float = 0.5


@dataclass
class ContractResult:
    """
    Result of executing a winning bid
    
    Attributes:
    - success: whether execution succeeded
    - agent_name: which agent executed
    - output: the actual output/result
    - error: error message if failed
    - execution_time_ms: how long execution took
    """
    success: bool
    agent_name: str
    output: Dict[str, Any]
    error: Optional[str] = None
    execution_time_ms: float = 0.0


class BaseAgent(ABC):
    """
    Abstract base class for all A-SDT agents
    
    Agents participate in contract-net protocol:
    1. Announcement: manager announces task
    2. Bidding: each agent prepares_bid()
    3. Awarding: manager selects highest bid (with reliability weighting)
    4. Execution: winning agent executes_action()
    
    Implements: Soil estimation, Weather forecast, Market queries, 
    Recommendation composition, Drought monitoring
    """

    def __init__(self, name: str, timeout_seconds: float = 30.0):
        """
        Initialize agent
        
        Args:
        - name: unique identifier (e.g., "soil_agent", "weather_agent")
        - timeout_seconds: max time for prepare_bid and execute_action
        """
        self.name = name
        self.timeout_seconds = timeout_seconds
        self.reliability_history = []  # For exponential moving average
        self.alpha = 0.3  # EMA smoothing factor
        self.min_bid_value = 0.0
        self.max_bid_value = 1.0

    @abstractmethod
    async def prepare_bid(self, task_context: Dict[str, Any]) -> Optional[Bid]:
        """
        Prepare bid for contract-net protocol
        
        Must be implemented by each agent subclass
        
        Args:
        - task_context: task details including cluster_id, farm_ids, etc.
        
        Returns:
        - Bid with bid_value (0-1 confidence)
        - None if agent cannot perform task
        
        Timeout: if exceeds timeout_seconds, bid is rejected
        """
        pass

    @abstractmethod
    async def execute_action(self, bid: Bid) -> ContractResult:
        """
        Execute the winning bid
        
        Must be implemented by each agent subclass
        
        Args:
        - bid: the winning Bid object to execute
        
        Returns:
        - ContractResult with success/output/error
        
        Timeout: if exceeds timeout_seconds, execution is terminated
        """
        pass

    def update_reliability_score(self, outcome_quality: float):
        """
        Update exponential moving average of agent reliability
        
        Called after each successful execution to track performance
        
        Args:
        - outcome_quality: 0-1 score of execution quality
        """
        self.reliability_history.append(outcome_quality)

        if len(self.reliability_history) == 1:
            current_ema = outcome_quality
        else:
            current_ema = (
                self.alpha * outcome_quality
                + (1 - self.alpha) * self.reliability_history[-2]
            )

        self.reliability_history[-1] = current_ema
        logger.info(f"[{self.name}] Reliability updated: {current_ema:.3f}")

    def get_current_reliability(self) -> float:
        """Get current exponential moving average reliability score"""
        return self.reliability_history[-1] if self.reliability_history else 0.5

    def adjust_bid_value(self, raw_bid: float) -> float:
        """
        Adjust raw bid value by reliability score
        
        Rewards consistent, reliable agents; penalizes inconsistent ones
        
        Formula: adjusted_bid = raw_bid * (0.5 + 0.5 * reliability_score)
        This ensures reliable agents get up to 1.0x boost, unreliable get 0.5x penalty
        """
        reliability = self.get_current_reliability()
        adjustment_factor = 0.5 + 0.5 * reliability
        adjusted = raw_bid * adjustment_factor
        return min(adjusted, self.max_bid_value)

    async def timeout_handler(self, operation: str, timeout_seconds: float):
        """
        Handle timeout for bid preparation or execution
        
        Log timeout event and update reliability
        """
        logger.warning(
            f"[{self.name}] Timeout during {operation} "
            f"(limit: {timeout_seconds}s)"
        )
        self.update_reliability_score(0.0)  # Zero reliability for timeout
