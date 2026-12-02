"""Platform-specific Playwright adapters for zero-token automated applications."""

from .indeed import IndeedAdapter
from .wellfound import WellfoundAdapter

__all__ = ["IndeedAdapter", "WellfoundAdapter"]
