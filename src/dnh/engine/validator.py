from __future__ import annotations
from dnh.engine.models import Ruleset, Character

_VALID_MODIFIER_FORMULAS = {"attribute_value", "(attribute_value - 10) / 2"}

_TOOL_REQUIRED_ARGS: dict[str, list[str]] = {
    "request_check": ["actor", "attribute", "difficulty_tier"],
    "start_contest": ["participants"],
    "end_contest": [],
    "apply_status": ["actor", "status_key"],
    "modify_resource": ["actor", "resource_key", "delta"],
    "modify_inventory": ["op", "actor", "item"],
    "move_actor": ["actor", "location"],
    "compel": ["target", "action", "source_npc", "attribute_for_resist"],
    "advance_goal": ["npc", "goal_id"],
    "advance_time": ["amount"],
    "set_relationship": ["npc", "axis", "delta"],
    "remember": ["actor", "fact"],
    "query_state": ["scope"],
}


class Validator:
    def validate_ruleset(self, ruleset: Ruleset) -> None:
        attr_keys = {a.key for a in ruleset.attributes}

        for skill in ruleset.skills:
            if skill.attribute not in attr_keys:
                raise ValueError(
                    f"Skill '{skill.key}' references unknown attribute '{skill.attribute}'"
                )

        for status in ruleset.statuses:
            for mod in status.modifiers:
                if mod.target not in attr_keys:
                    raise ValueError(
                        f"Status '{status.key}' modifier targets unknown attribute '{mod.target}'"
                    )

        if ruleset.social.resist_attribute not in attr_keys:
            raise ValueError(
                f"social.resist_attribute '{ruleset.social.resist_attribute}' not in attributes"
            )

        if ruleset.modifier_formula not in _VALID_MODIFIER_FORMULAS:
            raise ValueError(
                f"Unknown modifier_formula '{ruleset.modifier_formula}'. "
                f"Valid options: {sorted(_VALID_MODIFIER_FORMULAS)}"
            )

    def validate_character(self, char: Character, ruleset: Ruleset) -> None:
        if char.ruleset_id != ruleset.id:
            raise ValueError(
                f"Character ruleset_id '{char.ruleset_id}' does not match ruleset '{ruleset.id}'"
            )

        attr_keys = {a.key for a in ruleset.attributes}
        for key in char.attributes:
            if key not in attr_keys:
                raise ValueError(f"Character has unknown attribute key '{key}'")

        skill_keys = {s.key for s in ruleset.skills}
        for key in char.skills:
            if key not in skill_keys:
                raise ValueError(f"Character has unknown skill key '{key}'")

        resource_keys = {r.key for r in ruleset.resources}
        for key in char.resources:
            if key not in resource_keys:
                raise ValueError(f"Character has unknown resource key '{key}'")

        status_keys = {s.key for s in ruleset.statuses}
        for active in char.statuses:
            if active.key not in status_keys:
                raise ValueError(f"Character has unknown status key '{active.key}'")

    def validate_tool_call(self, call: dict) -> None:
        name = call.get("name", "")
        if name not in _TOOL_REQUIRED_ARGS:
            raise ValueError(f"Unknown tool '{name}'")

        args = call.get("args", {})
        for required in _TOOL_REQUIRED_ARGS[name]:
            if required not in args:
                raise ValueError(
                    f"Tool '{name}' missing required arg '{required}'"
                )
