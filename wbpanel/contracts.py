"""Public, static parts of element contracts. Never grant device permissions here."""
from .registry import REGISTRY


def describe(cls):
    # Resolve inherited packages and imported/merged actions (e.g. light) at runtime.
    meta = cls.element.metadata
    obj = cls()
    actions = {}
    for name, (role, param, kind) in getattr(meta, 'ACTIONS', {}).items():
        value_type = ('boolean' if kind == 'boolean' else
                      'number' if kind in ('percent', 'position', 'kelvin', 'temperature') else 'string')
        rule = {'type': value_type}
        if kind in ('percent', 'position'):
            rule.update(minimum=0, maximum=100)
        actions[name] = dict(role=role, properties={param: rule} if param else {})
    for name, param in getattr(meta, 'SERVICE_ACTIONS', {}).items():
        actions[name] = dict(role=None, properties={param: {'type': 'string'}})
    return dict(kind=meta.KIND, actions=actions, states=sorted(getattr(meta, 'STATES', {})),
                series=getattr(meta, "SERIES_STATE", None),
                reads=list(getattr(meta, 'SERVICE_READS', ())),
                presentation=getattr(meta, 'PRESENTATION_ONLY', False),
                bindings=[dict(role=r.name, field=obj.field_of(r), label=r.label,
                               required=r.required, writable=r.writable,
                               command_field=obj.command_of(r)) for r in obj.schema()])


def device_parameters():
    """Union across types. E.g. scene is optional for run_scene on a single scene."""
    from . import tiles  # populate REGISTRY
    groups = {}
    for cls in REGISTRY.values():
        for name, spec in describe(cls)['actions'].items():
            if spec['role'] is not None:
                groups.setdefault(name, []).append(spec['properties'])
    for name, variants in sorted(groups.items()):
        params = {}
        for variant in variants:
            for field, rule in variant.items():
                if params.setdefault(field, rule) != rule:
                    raise ValueError('Несовместимые контракты ' + name)
        yield name, [(field, rule, all(field in v for v in variants))
                     for field, rule in params.items()]
