"""Pure display formatting rules for observed Modbus map values."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from modbus_live_scan.domain.map import MapCell, RawValue

type DisplayRawValue = int | bool | tuple[bool, ...] | None
type JsonValue = str | int | bool | None | list["JsonValue"] | dict[str, "JsonValue"]


class DisplayMode(StrEnum):
    RAW = "raw"
    DECIMAL = "decimal"
    HEXADECIMAL = "hexadecimal"
    BIT_LIST = "bit_list"


@dataclass(frozen=True, slots=True)
class BitLabel:
    bit: int
    label: str
    zero_text: str | None = None
    one_text: str | None = None


@dataclass(frozen=True, slots=True)
class DisplayRule:
    mode: DisplayMode | str = DisplayMode.RAW
    bit_labels: tuple[BitLabel, ...] = ()
    include_inactive_bits: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", _display_mode(self.mode))
        _reject_negative_bit_labels(self.bit_labels)


@dataclass(frozen=True, slots=True)
class FormattedBit:
    bit: int
    label: str | None
    active: bool

    def to_record(self) -> dict[str, JsonValue]:
        return {
            "bit": self.bit,
            "label": self.label,
            "active": self.active,
        }


@dataclass(frozen=True, slots=True)
class FormattedValue:
    mode: DisplayMode
    text: str
    raw_value: DisplayRawValue
    value_width: int | None
    bits: tuple[FormattedBit, ...] = ()

    def to_record(self) -> dict[str, JsonValue]:
        raw_value: JsonValue
        if isinstance(self.raw_value, tuple):
            raw_value = list(self.raw_value)
        else:
            raw_value = self.raw_value

        return {
            "mode": self.mode.value,
            "text": self.text,
            "raw_value": raw_value,
            "value_width": self.value_width,
            "bits": [bit.to_record() for bit in self.bits],
        }


def format_cell_value(cell: MapCell, rule: DisplayRule | None = None) -> FormattedValue:
    active_rule = _active_rule(rule)
    if cell.raw_value is None:
        return FormattedValue(
            mode=active_rule.mode,
            text="",
            raw_value=None,
            value_width=None,
        )

    return format_raw_value(cell.raw_value, active_rule)


def format_raw_value(raw_value: RawValue, rule: DisplayRule | None = None) -> FormattedValue:
    active_rule = _active_rule(rule)
    if active_rule.mode == DisplayMode.BIT_LIST:
        return _format_bit_mask(raw_value, active_rule)

    return FormattedValue(
        mode=active_rule.mode,
        text=_format_scalar_text(raw_value, active_rule.mode),
        raw_value=raw_value.value,
        value_width=raw_value.value_width,
    )


def format_bit_values(
    raw_values: tuple[RawValue, ...],
    rule: DisplayRule | None = None,
) -> FormattedValue:
    active_rule = _active_rule(rule)
    states = tuple(bool(raw_value.value) for raw_value in raw_values)
    value_width = len(states)

    if active_rule.mode == DisplayMode.BIT_LIST:
        bits = _formatted_bits_from_states(states, active_rule)
        return FormattedValue(
            mode=active_rule.mode,
            text=_format_bit_text(bits),
            raw_value=states,
            value_width=value_width,
            bits=bits,
        )

    bit_mask = _bit_mask_from_states(states)
    return FormattedValue(
        mode=active_rule.mode,
        text=_format_int_text(bit_mask, value_width, active_rule.mode),
        raw_value=states,
        value_width=value_width,
    )


def _active_rule(rule: DisplayRule | None) -> DisplayRule:
    if rule is None:
        return DisplayRule()
    return rule


def _display_mode(mode: DisplayMode | str) -> DisplayMode:
    try:
        return DisplayMode(mode)
    except ValueError as exc:
        msg = f"unsupported display mode: {mode}"
        raise ValueError(msg) from exc


def _reject_negative_bit_labels(bit_labels: tuple[BitLabel, ...]) -> None:
    for bit_label in bit_labels:
        if bit_label.bit < 0:
            msg = f"bit label index must be non-negative: {bit_label.bit}"
            raise ValueError(msg)


def _format_scalar_text(raw_value: RawValue, mode: DisplayMode) -> str:
    if mode == DisplayMode.RAW:
        return _raw_text(raw_value.value)
    return _format_int_text(int(raw_value.value), raw_value.value_width, mode)


def _format_int_text(value: int, value_width: int, mode: DisplayMode) -> str:
    if mode == DisplayMode.HEXADECIMAL:
        return _hex_text(value, value_width)
    return str(value)


def _format_bit_mask(raw_value: RawValue, rule: DisplayRule) -> FormattedValue:
    value = int(raw_value.value)
    width = raw_value.value_width
    states = tuple(bool(value & (1 << bit)) for bit in range(width))
    bits = _formatted_bits_from_states(states, rule)
    return FormattedValue(
        mode=rule.mode,
        text=_format_bit_text(bits),
        raw_value=raw_value.value,
        value_width=raw_value.value_width,
        bits=bits,
    )


def _formatted_bits_from_states(
    states: tuple[bool, ...],
    rule: DisplayRule,
) -> tuple[FormattedBit, ...]:
    labels = {label.bit: label.label for label in rule.bit_labels}
    return tuple(
        FormattedBit(bit=bit, label=labels.get(bit), active=active)
        for bit, active in enumerate(states)
        if active or rule.include_inactive_bits
    )


def _format_bit_text(bits: tuple[FormattedBit, ...]) -> str:
    if not bits:
        return "none"

    return ", ".join(
        f"{bit.bit}:{_bit_name(bit)}={int(bit.active)}" for bit in bits
    )


def _bit_name(bit: FormattedBit) -> str:
    if bit.label is not None:
        return bit.label
    return f"bit_{bit.bit}"


def _bit_mask_from_states(states: tuple[bool, ...]) -> int:
    value = 0
    for bit, active in enumerate(states):
        if active:
            value |= 1 << bit
    return value


def _hex_text(value: int, value_width: int) -> str:
    digits = max(1, (value_width + 3) // 4)
    mask = (1 << value_width) - 1
    return f"0x{value & mask:0{digits}X}"


def _raw_text(value: int | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


__all__ = [
    "BitLabel",
    "DisplayMode",
    "DisplayRawValue",
    "DisplayRule",
    "FormattedBit",
    "FormattedValue",
    "format_bit_values",
    "format_cell_value",
    "format_raw_value",
]
