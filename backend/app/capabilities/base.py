import abc
from typing import Any, Dict

from app.core.task_context import TaskContext


class BaseCapability(abc.ABC):
    """
    Base class for all capabilities in FounderOS.
    """

    @abc.abstractmethod
    async def execute(self, context: TaskContext) -> Dict[str, Any]:
        """
        Executes the capability given a TaskContext.

        Returns:
            A dictionary containing the results (e.g. status, generated plans, messages).
        """
        pass
