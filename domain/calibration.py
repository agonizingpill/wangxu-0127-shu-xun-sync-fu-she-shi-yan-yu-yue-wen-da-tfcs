"""交班校准领域模块的兼容入口。

任务实现主体在 :mod:`domain.shift`（与本仓库 command/handler 架构一致）。
本模块仅提供 ``calibration`` 命名下的同名再导出，方便按“校准/calibration”
命名查找的校验脚本或测试直接导入。
"""
from domain.shift import (  # noqa: F401
    BING_SPIKE_EXPERIMENT,
    BING_SPIKE_READING,
    DEFAULT_SHIFT_ID,
    NEXT_SHIFT_OF,
    NOMINAL_READING,
    NOMINAL_SCORE,
    READINGS_PER_SCORE,
    STATIONS,
    TOLERANCE_GRIDS,
    TOLERANCE_HIGH,
    TOLERANCE_LOW,
    YI_SHIFTED_READING,
    active_hold,
    benchmark_queries,
    build_decision,
    evaluate_shift,
    issue_order,
    inspect_order,
    list_corrections,
    list_orders,
    list_registrations,
    query_result,
    record_correction,
    render_order_document,
    resume_booking,
    scenario_rows,
    seed_scenario,
    shift_result,
)
