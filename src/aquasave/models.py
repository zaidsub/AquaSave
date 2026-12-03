"""Domain classes for AquaSave: a Field and the sensors placed in it.

Field is not part of the sensor hierarchy. A field simply has sensors that
point to it through field_id (composition). The sensors share one base class
and each subclass overrides check(), so reports.py can call sensor.check()
without caring which kind of sensor it is (polymorphism).
"""

from aquasave import validators

# Readings between 22:00 and 04:59 should never show water flowing.
# Watering is scheduled in the morning, so flow at night means a leak.
NIGHT_HOURS = {22, 23, 0, 1, 2, 3, 4}
LEAK_THRESHOLD_L = 1.0   # litres; anything above this at night is a leak
RAIN_THRESHOLD_MM = 2.0  # mm; this much rain is enough to skip watering

# Generic limits for a soil sensor that is checked without its field
DEFAULT_MIN_MOISTURE = 20.0
DEFAULT_MAX_MOISTURE = 60.0


class Field:
    """A piece of land with one crop and the moisture range that crop needs."""

    def __init__(self, field_id: str, crop: str, area_m2: float,
                 min_moisture: float, max_moisture: float):
        """Validate and store every value. Raises ValueError on bad input."""
        self.field_id = validators.validate_field_id(field_id)
        self.crop = validators.clean_crop(crop)
        self.area_m2 = validators.validate_number(area_m2, "area", minimum=0.01)
        self.min_moisture, self.max_moisture = self._check_limits(min_moisture, max_moisture)

    @staticmethod
    def _check_limits(min_moisture: object, max_moisture: object) -> tuple[float, float]:
        """Both limits must be percentages and the minimum must be below the maximum."""
        low = validators.validate_number(min_moisture, "minimum moisture", 0, 100)
        high = validators.validate_number(max_moisture, "maximum moisture", 0, 100)
        if low >= high:
            raise ValueError(f"minimum moisture ({low:g}%) must be lower than maximum ({high:g}%)")
        return low, high

    def needs_water(self, moisture: float) -> bool:
        """True if the soil is drier than this crop's minimum."""
        return moisture < self.min_moisture

    def too_wet(self, moisture: float) -> bool:
        """True if the soil is wetter than this crop's maximum."""
        return moisture > self.max_moisture

    def update(self, crop: str | None = None, area_m2: float | None = None,
               min_moisture: float | None = None, max_moisture: float | None = None) -> None:
        """Change only the values that were given. Nothing changes if any value is invalid."""
        new_crop = validators.clean_crop(crop) if crop is not None else self.crop
        new_area = (validators.validate_number(area_m2, "area", minimum=0.01)
                    if area_m2 is not None else self.area_m2)
        low, high = self._check_limits(
            self.min_moisture if min_moisture is None else min_moisture,
            self.max_moisture if max_moisture is None else max_moisture,
        )
        self.crop, self.area_m2 = new_crop, new_area
        self.min_moisture, self.max_moisture = low, high

    def to_dict(self) -> dict:
        """The dict saved in records.json."""
        return {
            "field_id": self.field_id,
            "crop": self.crop,
            "area_m2": self.area_m2,
            "min_moisture": self.min_moisture,
            "max_moisture": self.max_moisture,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Field":
        """Rebuild a Field from records.json. Missing keys raise ValueError."""
        if not isinstance(d, dict):
            raise ValueError("a field record must be a dict")
        try:
            return cls(d["field_id"], d["crop"], d["area_m2"], d["min_moisture"], d["max_moisture"])
        except KeyError as missing:
            raise ValueError(f"field record is missing {missing}") from None

    def __str__(self) -> str:
        """One readable line, used by the list command."""
        return (f"{self.field_id}  {self.crop:<12} {self.area_m2:>8g} m2  "
                f"moisture {self.min_moisture:g}-{self.max_moisture:g}%")

    def __repr__(self) -> str:
        """Short form shown when debugging."""
        return f"Field({self.field_id!r}, {self.crop!r})"


class Sensor:
    """Base class. Subclasses set kind and unit and must override check()."""

    kind = "sensor"
    unit = ""

    def __init__(self, sensor_id: str, field_id: str):
        """Validate the IDs. The ID prefix must match the kind (SM soil, FM flow, WS weather)."""
        self.sensor_id = validators.validate_sensor_id(sensor_id, self.kind)
        self.field_id = validators.validate_field_id(field_id, allow_all=self.kind == "weather")

    def check(self, value: float, hour: int | None = None, field: Field | None = None) -> str:
        """Return a status word for one reading, e.g. 'ok', 'dry', 'leak', 'rain'."""
        raise NotImplementedError("each sensor type must define its own check()")

    @staticmethod
    def is_valid_id(sensor_id: str) -> bool:
        """Format check that needs no sensor object."""
        return validators.is_valid_sensor_id(sensor_id)

    def to_dict(self) -> dict:
        """The dict saved in records.json. 'kind' tells from_dict which class to build."""
        return {"kind": self.kind, "sensor_id": self.sensor_id, "field_id": self.field_id}

    @classmethod
    def from_dict(cls, d: dict) -> "Sensor":
        """Build the right subclass from the 'kind' key: soil, flow or weather."""
        if not isinstance(d, dict):
            raise ValueError("a sensor record must be a dict")
        try:
            subclass = SENSOR_CLASSES[validators.validate_kind(d["kind"])]
            return subclass(d["sensor_id"], d["field_id"])
        except KeyError as missing:
            raise ValueError(f"sensor record is missing {missing}") from None

    def __str__(self) -> str:
        """One readable line, used by the list command."""
        return f"{self.sensor_id}  {self.kind:<8} field {self.field_id}"

    def __repr__(self) -> str:
        """Short form shown when debugging, with the real class name."""
        return f"{type(self).__name__}({self.sensor_id!r}, {self.field_id!r})"


class SoilMoistureSensor(Sensor):
    """Measures soil moisture in %."""

    kind = "soil"
    unit = "%"

    def __init__(self, sensor_id: str, field_id: str):
        """Let the base class validate the IDs."""
        super().__init__(sensor_id, field_id)

    def check(self, value: float, hour: int | None = None, field: Field | None = None) -> str:
        """'dry' below the field's minimum, 'wet' above its maximum, otherwise 'ok'."""
        low = field.min_moisture if field else DEFAULT_MIN_MOISTURE
        high = field.max_moisture if field else DEFAULT_MAX_MOISTURE
        if value < low:
            return "dry"
        if value > high:
            return "wet"
        return "ok"


class FlowMeter(Sensor):
    """Measures litres of water that went through the pipe since the last reading."""

    kind = "flow"
    unit = "L"

    def __init__(self, sensor_id: str, field_id: str):
        """Let the base class validate the IDs."""
        super().__init__(sensor_id, field_id)

    def check(self, value: float, hour: int | None = None, field: Field | None = None) -> str:
        """'leak' if water flows at night (nothing is scheduled then), otherwise 'ok'."""
        if hour is not None and hour in NIGHT_HOURS and value > LEAK_THRESHOLD_L:
            return "leak"
        return "ok"


class WeatherStation(Sensor):
    """Measures rainfall in mm. Usually covers every field (field_id 'ALL')."""

    kind = "weather"
    unit = "mm"

    def __init__(self, sensor_id: str, field_id: str = validators.ALL_FIELDS):
        """Let the base class validate the IDs. The field defaults to ALL."""
        super().__init__(sensor_id, field_id)

    def check(self, value: float, hour: int | None = None, field: Field | None = None) -> str:
        """'rain' if there is enough rain to skip watering, otherwise 'ok'."""
        return "rain" if value >= RAIN_THRESHOLD_MM else "ok"


# Lookup used by Sensor.from_dict
SENSOR_CLASSES = {
    "soil": SoilMoistureSensor,
    "flow": FlowMeter,
    "weather": WeatherStation,
}
