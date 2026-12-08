import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from backend.domain.geometry import Coordinate
from backend.providers.tomtom import Place


_OFFSET_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


class GeocodeInput(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=120)


class StringField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError("Enter a string.")
        return super().to_internal_value(data)


class PlaceInput(serializers.Serializer):
    label = StringField(max_length=250)
    position = serializers.JSONField()
    timeZone = StringField(max_length=100, allow_null=True)

    def validate_position(self, value):
        if not isinstance(value, list) or len(value) != 2 or any(
            type(component) not in (int, float) for component in value
        ):
            raise serializers.ValidationError("Enter a longitude and latitude as two numbers.")
        longitude, latitude = value
        try:
            return Coordinate(latitude, longitude)
        except ValueError:
            raise serializers.ValidationError("Longitude or latitude is out of range.") from None

    def validate_timeZone(self, value):
        if value is not None:
            try:
                ZoneInfo(value)
            except (ValueError, ZoneInfoNotFoundError):
                raise serializers.ValidationError("Enter a valid IANA time zone.") from None
        return value

    def validate(self, attrs):
        return Place(attrs["label"], attrs["position"], attrs["timeZone"])


class PlanInput(serializers.Serializer):
    origin = PlaceInput()
    destination = PlaceInput()
    departureAt = StringField(max_length=40)
    cargoLbs = serializers.JSONField()
    intervalMiles = serializers.JSONField(default=25)

    def validate_cargoLbs(self, value):
        if type(value) not in (int, float) or not 0 <= value <= 50_000:
            raise serializers.ValidationError("Enter a number from 0 to 50,000.")
        return value

    def validate_intervalMiles(self, value):
        if type(value) is not int or value not in (10, 25, 50):
            raise serializers.ValidationError("Choose 10, 25, or 50 miles.")
        return value

    def validate(self, attrs):
        origin, destination = attrs["origin"], attrs["destination"]
        if origin.coordinate == destination.coordinate:
            raise serializers.ValidationError({"destination.position": "Choose a different destination."})

        now = self.context["now"]
        value = attrs["departureAt"]
        zone = ZoneInfo(origin.time_zone) if origin.time_zone else None
        if value == "now":
            attrs["departureAt"] = now.astimezone(zone or timezone.utc)
            return attrs

        if not _OFFSET_TIMESTAMP.fullmatch(value):
            raise serializers.ValidationError({"departureAt": "Enter a date and time with a UTC offset."})
        try:
            departure = datetime.fromisoformat(value)
            instant = departure.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            raise serializers.ValidationError({"departureAt": "Enter a valid departure time."}) from None

        if not now <= instant <= now + timedelta(days=7):
            raise serializers.ValidationError({"departureAt": "Choose a time from now through seven days ahead."})
        if zone is not None:
            local = instant.astimezone(zone)
            if departure.utcoffset() != local.utcoffset():
                raise serializers.ValidationError({"departureAt": "Use a valid local time and offset for the origin."})
        attrs["departureAt"] = departure
        return attrs
