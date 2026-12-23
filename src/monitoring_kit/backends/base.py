class BasePrometheusBackend:
    def __init__(self, alias=None):
        self.alias = alias

    def query(self, expression):
        raise NotImplementedError('Subclasses of BasePrometheusBackend must implement query().')

    def query_range(self, expression, start, end, step):
        raise NotImplementedError('Subclasses of BasePrometheusBackend must implement query_range().')

    def active_targets(self):
        raise NotImplementedError('Subclasses of BasePrometheusBackend must implement active_targets().')
