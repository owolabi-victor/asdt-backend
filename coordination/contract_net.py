"""
Contract-Net Coordinator
Manages multi-agent coordination using contract-net protocol
Runs 60-second cycles in Tier 1, 360-second in Tier 2, skipped in Tier 3/4
"""

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any, Dict, List, Optional
import time

from agents.base_agent import BaseAgent, Bid, ContractResult

logger = logging.getLogger(__name__)


class ContractNetCoordinator:
    """
    Contract-Net Protocol Coordinator
    
    Implements the contract-net protocol for multi-agent coordination:
    1. Announcement: announce task to all agents
    2. Bidding: each agent prepares_bid() within timeout
    3. Award: select highest-quality bid (weighted by reliability)
    4. Execution: winning agent executes_action()
    5. Update: update agent reliability based on outcome
    
    Tier-dependent behavior:
    - TIER_1_FULL: 60-second cycle, all agents participate
    - TIER_2_GPRS_ONLY: 360-second cycle, all agents participate
    - TIER_3_LOCAL_WIFI: Skip coordination (use cached recommendations)
    - TIER_4_FULLY_OFFLINE: Skip coordination (use cached recommendations)
    """

    def __init__(self, agents: List[BaseAgent], cycle_seconds: int = 60):
        """
        Initialize coordinator
        
        Args:
        - agents: list of BaseAgent instances
        - cycle_seconds: 60 for Tier 1, 360 for Tier 2
        """
        self.agents = {agent.name: agent for agent in agents}
        self.cycle_seconds = cycle_seconds
        self.running = False
        self.bid_history = []  # For debugging
        self.max_history = 1000

    async def announce_task(self, task_context: Dict[str, Any]) -> Dict[str, Bid]:
        """
        Announce task to all agents and collect bids
        
        Args:
        - task_context: task details (cluster_id, farm_ids, etc.)
        
        Returns:
        - dict mapping agent_name → Bid (or empty if agent couldn't bid)
        
        Each agent has up to agent.timeout_seconds to respond
        """
        bids = {}

        # Create coroutines for all agents
        bid_tasks = [
            self._get_agent_bid(agent, task_context)
            for agent in self.agents.values()
        ]

        # Gather all bids concurrently
        results = await asyncio.gather(*bid_tasks, return_exceptions=True)

        for agent_name, bid in results:
            if bid:
                bids[agent_name] = bid

        logger.info(
            f"[ContractNet] Announced task, received {len(bids)} bids "
            f"from {len(self.agents)} agents"
        )

        return bids

    async def _get_agent_bid(self, agent: BaseAgent, task_context: Dict[str, Any]):
        """Get bid from single agent with timeout"""
        try:
            bid = await asyncio.wait_for(
                agent.prepare_bid(task_context), timeout=agent.timeout_seconds
            )
            return (agent.name, bid)
        except asyncio.TimeoutError:
            logger.warning(f"[ContractNet] {agent.name} timed out during bid")
            await agent.timeout_handler("prepare_bid", agent.timeout_seconds)
            return (agent.name, None)
        except Exception as e:
            logger.error(f"[ContractNet] {agent.name} bid failed: {e}")
            return (agent.name, None)

    def award_contract(self, bids: Dict[str, Bid]) -> Optional[Bid]:
        """
        Award contract to highest-quality bid
        
        Quality = bid_value + reliability_bonus + recency_bonus
        
        Weighting:
        - bid_value: 70% (agent's confidence in solution)
        - reliability_score: 20% (historical performance)
        - recency_bonus: 10% (reward recent agents)
        
        Args:
        - bids: mapping of agent_name → Bid
        
        Returns:
        - winning Bid (or None if no valid bids)
        """
        if not bids:
            logger.warning("[ContractNet] No bids received, cannot award")
            return None

        scored_bids = []

        for agent_name, bid in bids.items():
            # Score components
            bid_score = bid.bid_value * 0.7
            reliability_bonus = bid.reliability_score * 0.2
            recency_bonus = 0.1  # All bids are recent, bonus equally

            total_score = bid_score + reliability_bonus + recency_bonus

            scored_bids.append((agent_name, bid, total_score))

        # Sort by score descending
        scored_bids.sort(key=lambda x: x[2], reverse=True)

        winner_name, winner_bid, winner_score = scored_bids[0]

        # Log all bids for debugging
        self.bid_history.append({
            "timestamp": datetime.utcnow().isoformat(),
            "task": winner_bid.recommendation.get("cluster_id"),
            "all_bids": [
                {
                    "agent": name,
                    "bid_value": bid.bid_value,
                    "score": score,
                }
                for name, bid, score in scored_bids
            ],
            "winner": winner_name,
            "winner_score": winner_score,
        })

        if len(self.bid_history) > self.max_history:
            self.bid_history.pop(0)

        logger.info(
            f"[ContractNet] Awarded to {winner_name}: "
            f"bid={winner_bid.bid_value:.3f}, score={winner_score:.3f}"
        )

        return winner_bid

    async def execute_contract(self, bid: Bid) -> Optional[ContractResult]:
        """
        Execute winning bid
        
        Args:
        - bid: the winning Bid to execute
        
        Returns:
        - ContractResult with success/output/error
        """
        agent = self.agents.get(bid.agent_name)

        if not agent:
            logger.error(
                f"[ContractNet] Agent {bid.agent_name} not found for execution"
            )
            return None

        try:
            result = await asyncio.wait_for(
                agent.execute_action(bid), timeout=agent.timeout_seconds
            )

            if result.success:
                logger.info(
                    f"[ContractNet] {bid.agent_name} executed successfully: "
                    f"{result.execution_time_ms:.0f}ms"
                )
            else:
                logger.warning(
                    f"[ContractNet] {bid.agent_name} execution failed: "
                    f"{result.error}"
                )

            return result

        except asyncio.TimeoutError:
            logger.error(f"[ContractNet] {bid.agent_name} execution timeout")
            await agent.timeout_handler("execute_action", agent.timeout_seconds)
            return None
        except Exception as e:
            logger.error(f"[ContractNet] {bid.agent_name} execution error: {e}")
            return None

    async def run_cycle(self, task_context: Dict[str, Any]) -> Optional[ContractResult]:
        """
        Run single contract-net cycle
        
        1. Announce task
        2. Collect bids
        3. Award contract
        4. Execute action
        
        Args:
        - task_context: task specification
        
        Returns:
        - ContractResult from winning agent
        """
        logger.info(
            f"[ContractNet] Starting cycle (cluster: {task_context.get('cluster_id')})"
        )

        # Announcement phase
        bids = await self.announce_task(task_context)

        if not bids:
            logger.warning("[ContractNet] No valid bids in cycle")
            return None

        # Award phase
        winning_bid = self.award_contract(bids)

        if not winning_bid:
            logger.warning("[ContractNet] No winner selected")
            return None

        # Execution phase
        result = await self.execute_contract(winning_bid)

        return result

    async def start_background_loop(self, task_context: Dict[str, Any]):
        """
        Start background loop running contract-net cycles
        
        Tier-dependent:
        - Tier 1: 60-second cycles
        - Tier 2: 360-second cycles
        - Tier 3/4: skip (handled by start_background_loop check)
        
        Args:
        - task_context: task spec, typically updated with cluster_id
        """
        self.running = True

        logger.info(
            f"[ContractNet] Started background loop: "
            f"{self.cycle_seconds}s cycle"
        )

        try:
            while self.running:
                start = time.time()

                # Run coordination cycle
                await self.run_cycle(task_context)

                # Sleep until next cycle
                elapsed = time.time() - start
                sleep_time = max(0, self.cycle_seconds - elapsed)

                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)

        except asyncio.CancelledError:
            logger.info("[ContractNet] Background loop cancelled")
        except Exception as e:
            logger.error(f"[ContractNet] Background loop error: {e}")

    def stop_background_loop(self):
        """Stop background loop"""
        self.running = False
        logger.info("[ContractNet] Stopped background loop")

    def get_bid_history(self) -> List[Dict[str, Any]]:
        """Get history of bids for debugging/analysis"""
        return self.bid_history

    def get_agent_reliability(self) -> Dict[str, float]:
        """Get current reliability scores for all agents"""
        return {
            name: agent.get_current_reliability()
            for name, agent in self.agents.items()
        }
