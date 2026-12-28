from rest_framework import serializers

from .panels import RANGES


class SeriesQuerySerializer(serializers.Serializer):
    range = serializers.ChoiceField(choices=list(RANGES), default='1h')
    max_points = serializers.IntegerField(min_value=10, max_value=500, default=120)


class TablesQuerySerializer(serializers.Serializer):
    range = serializers.ChoiceField(choices=list(RANGES), default='1h')
    limit = serializers.IntegerField(min_value=1, max_value=50, default=10)


class StatSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()  # pyright: ignore[reportAssignmentType]
    unit = serializers.CharField()
    value = serializers.FloatField(allow_null=True)
    warning = serializers.FloatField(allow_null=True)
    critical = serializers.FloatField(allow_null=True)
    status = serializers.ChoiceField(choices=['ok', 'warning', 'critical'], allow_null=True)


class AlertSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    severity = serializers.CharField(allow_null=True)
    state = serializers.ChoiceField(choices=['firing', 'pending'])
    summary = serializers.CharField(allow_blank=True)
    description = serializers.CharField(allow_blank=True)
    active_since = serializers.DateTimeField(allow_null=True)
    labels = serializers.DictField(child=serializers.CharField())


class TargetSerializer(serializers.Serializer):
    job = serializers.CharField()
    instance = serializers.CharField()
    health = serializers.ChoiceField(choices=['up', 'down', 'unknown'])
    last_scrape = serializers.DateTimeField(allow_null=True)
    last_scrape_seconds = serializers.FloatField(allow_null=True)
    last_error = serializers.CharField(allow_blank=True)


class PointSerializer(serializers.Serializer):
    time = serializers.IntegerField()
    value = serializers.FloatField()


class LineSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    points = PointSerializer(many=True)


class PanelSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    unit = serializers.CharField()
    series = LineSerializer(many=True)


class SeriesSerializer(serializers.Serializer):
    range = serializers.ChoiceField(choices=list(RANGES))
    step = serializers.IntegerField()
    panels = PanelSerializer(many=True)


class TableRowSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    method = serializers.CharField(allow_null=True)
    status = serializers.CharField(allow_null=True)
    value = serializers.FloatField()


class TableSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    unit = serializers.CharField()
    name_label = serializers.CharField()
    value_label = serializers.CharField()
    rows = TableRowSerializer(many=True)


class TablesSerializer(serializers.Serializer):
    range = serializers.ChoiceField(choices=list(RANGES))
    tables = TableSerializer(many=True)
