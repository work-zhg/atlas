"""共享内核：流程结构（c4-model/teamflow/code-templates.html 的 FlowStructure）和流程表单
（code-form.html，见 form.py）。

流程模板、流程市场、流程运行共用；纯函数，不依赖任何领域，也不碰数据库。
"""

from . import form
from .flow import FlowStructure, Issue, ReviewRule, StructureOut, structure_out

__all__ = ["FlowStructure", "Issue", "ReviewRule", "StructureOut", "form", "structure_out"]
