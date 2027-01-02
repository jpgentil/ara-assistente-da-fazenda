RECORD_WEIGHING = "record_weighing"
RECORD_VACCINATION = "record_vaccination"
RECORD_HANDLING = "record_handling"
RECORD_PASTURE = "record_pasture"
RECORD_PLANTING = "record_planting"
RECORD_HARVEST = "record_harvest"
RECORD_EXPENSE = "record_expense"
VIEW_WEIGHING = "view_weighing"
VIEW_VACCINATION = "view_vaccination"
VIEW_HANDLING = "view_handling"
VIEW_PASTURE = "view_pasture"
VIEW_PLANTING = "view_planting"
VIEW_HARVEST = "view_harvest"
VIEW_EXPENSE = "view_expense"
VIEW_AMOUNTS = "view_amounts"

HERD_RECORD_ACTIONS = frozenset(
    {
        RECORD_WEIGHING,
        RECORD_VACCINATION,
        RECORD_HANDLING,
        RECORD_PASTURE,
        RECORD_PLANTING,
        RECORD_HARVEST,
    }
)
HERD_VIEW_ACTIONS = frozenset(
    {VIEW_WEIGHING, VIEW_VACCINATION, VIEW_HANDLING, VIEW_PASTURE, VIEW_PLANTING, VIEW_HARVEST}
)
MONEY_ACTIONS = frozenset({RECORD_EXPENSE, VIEW_EXPENSE, VIEW_AMOUNTS})
ALL_ACTIONS = HERD_RECORD_ACTIONS | HERD_VIEW_ACTIONS | MONEY_ACTIONS

ROLE_ACTIONS = {
    "owner": ALL_ACTIONS,
    "manager": ALL_ACTIONS,
    "worker": HERD_RECORD_ACTIONS | HERD_VIEW_ACTIONS | frozenset({RECORD_EXPENSE}),
}

INTENT_RECORD_ACTION = {
    "weighing": RECORD_WEIGHING,
    "vaccination": RECORD_VACCINATION,
    "handling": RECORD_HANDLING,
    "pasture": RECORD_PASTURE,
    "planting": RECORD_PLANTING,
    "harvest": RECORD_HARVEST,
    "expense": RECORD_EXPENSE,
}

INTENT_VIEW_ACTION = {
    "weighing": VIEW_WEIGHING,
    "vaccination": VIEW_VACCINATION,
    "handling": VIEW_HANDLING,
    "pasture": VIEW_PASTURE,
    "planting": VIEW_PLANTING,
    "harvest": VIEW_HARVEST,
    "expense": VIEW_EXPENSE,
}


def allowed(role: str, action: str) -> bool:
    return action in ROLE_ACTIONS.get(role, frozenset())


def record_action_for(intent: str) -> str | None:
    return INTENT_RECORD_ACTION.get(intent)


def view_action_for(intent: str) -> str | None:
    return INTENT_VIEW_ACTION.get(intent)


def can_record(role: str, intent: str) -> bool:
    action = record_action_for(intent)
    if action is None:
        return False
    return allowed(role, action)


def can_view(role: str, intent: str) -> bool:
    action = view_action_for(intent)
    if action is None:
        return False
    if not allowed(role, action):
        return False
    return intent != "expense" or allowed(role, VIEW_AMOUNTS)
