"""CLI and HTTP command table for 束询 · 同步辐射实验预约问答."""
from domain import beams, policies, teams, proposals, answers, shift

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'beam': (beams.apply, TEAM),
    'inspect-beam': (beams.inspect, ALL),
    'history-beam': (beams.history, TEAM),
    'withdraw-beam': (beams.withdraw, ADMIN),
    'list-beam': (beams.available, ALL),
    'policy': (policies.apply, TEAM),
    'inspect-policy': (policies.inspect, ALL),
    'history-policy': (policies.history, TEAM),
    'withdraw-policy': (policies.withdraw, ADMIN),
    'list-policy': (policies.available, ALL),
    'team': (teams.apply, TEAM),
    'inspect-team': (teams.inspect, ALL),
    'history-team': (teams.history, TEAM),
    'withdraw-team': (teams.withdraw, ADMIN),
    'list-team': (teams.available, ALL),
    'proposal': (proposals.apply, TEAM),
    'inspect-proposal': (proposals.inspect, ALL),
    'history-proposal': (proposals.history, TEAM),
    'withdraw-proposal': (proposals.withdraw, ADMIN),
    'list-proposal': (proposals.available, ALL),
    'answer': (answers.apply, TEAM),
    'inspect-answer': (answers.inspect, ALL),
    'history-answer': (answers.history, TEAM),
    'withdraw-answer': (answers.withdraw, ADMIN),
    'list-answer': (answers.available, ALL),
    # 交班校准单场景（命令名保留多种直观别名，便于 CLI/HTTP 与校验脚本调用）。
    'shift-result': (shift.query_result, ALL),
    'calibration-result': (shift.query_result, ALL),
    'list-energy-registrations': (shift.list_registrations, ALL),
    'list-registrations': (shift.list_registrations, ALL),
    'issue-calibration-order': (shift.issue_order, TEAM),
    'issue-shift-order': (shift.issue_order, TEAM),
    'calibration-order': (shift.issue_order, TEAM),
    'inspect-calibration-order': (shift.inspect_order, ALL),
    'inspect-shift-order': (shift.inspect_order, ALL),
    'list-calibration-orders': (shift.list_orders, ALL),
    'list-shift-orders': (shift.list_orders, ALL),
    'record-energy-correction': (shift.record_correction, TEAM),
    'record-correction': (shift.record_correction, TEAM),
    'list-energy-corrections': (shift.list_corrections, ALL),
    'list-corrections': (shift.list_corrections, ALL),
    'resume-booking': (shift.resume_booking, TEAM),
    'resume-station-booking': (shift.resume_booking, TEAM),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-beam',
    'history-beam',
    'withdraw-beam',
    'list-beam',
    'policy',
    'inspect-policy',
    'history-policy',
    'withdraw-policy',
    'list-policy',
    'team',
    'inspect-team',
    'history-team',
    'withdraw-team',
    'list-team',
    'proposal',
    'inspect-proposal',
    'history-proposal',
    'withdraw-proposal',
    'list-proposal',
    'answer',
    'inspect-answer',
    'history-answer',
    'withdraw-answer',
    'list-answer',
    'shift-result',
    'calibration-result',
    'list-energy-registrations',
    'list-registrations',
    'inspect-calibration-order',
    'inspect-shift-order',
    'list-calibration-orders',
    'list-shift-orders',
    'list-energy-corrections',
    'list-corrections',
})


from domain import booking_dialogue
OPERATIONS['ask-beam-booking'] = (booking_dialogue.ask, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'ask-beam-booking'}
