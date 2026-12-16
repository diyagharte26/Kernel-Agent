"""KernelAgent: an open-source AI operations agent for Linux and SAP fleets. Bring your own LLM, give it a role."""
import warnings

# asyncssh still imports DSA support; the warning means nothing to an operator and only clutters the terminal.
warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")

__version__ = "0.1.0"
