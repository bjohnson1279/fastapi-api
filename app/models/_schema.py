"""SQL-owned table metadata. Never call create_all or use this as a migration source."""
import json
from pathlib import Path
from sqlalchemy import Column, Table, String, Text, Integer, Boolean, Numeric, Date, DateTime, Time, LargeBinary, PrimaryKeyConstraint, ForeignKeyConstraint, UniqueConstraint, CheckConstraint, text
from sqlalchemy.dialects.postgresql import UUID, JSONB, ENUM
from app.core.database import Base
from . import _enums

CONTRACT = json.loads(Path(__file__).with_name('schema_contract.json').read_text())
_enums_by_name = {name: ENUM(getattr(_enums, spec['name']), name=name, create_type=False,
                          values_callable=lambda cls: [item.value for item in cls])
                  for name, spec in CONTRACT['enums'].items()}

def column_type(name):
    if name in _enums_by_name:
        return _enums_by_name[name]
    if name.startswith('character varying('):
        return String(int(name.split('(')[1][:-1]))
    if name.startswith('numeric('):
        return Numeric(*map(int, name.split('(')[1][:-1].split(',')))
    return {'uuid': UUID(as_uuid=True), 'jsonb': JSONB(), 'text': Text(), 'integer': Integer(),
            'boolean': Boolean(), 'bytea': LargeBinary(), 'date': Date(),
            'timestamp with time zone': DateTime(timezone=True),
            'timestamp without time zone': DateTime(timezone=False),
            'time without time zone': Time(timezone=False)}[name]

for _name, _spec in CONTRACT['tables'].items():
    _primary_name, _primary = next((name, constraint['columns']) for name, constraint in _spec['constraints'].items() if constraint['kind'] == 'p')
    Table(_name, Base.metadata, *[
        Column(name, column_type(spec['type']), nullable=spec['nullable'],
               server_default=text(spec['default']) if spec['default'] is not None else None)
        for name, spec in _spec['columns'].items()], PrimaryKeyConstraint(*_primary, name=_primary_name))

_actions = {'a': 'NO ACTION', 'r': 'RESTRICT', 'c': 'CASCADE', 'n': 'SET NULL', 'd': 'SET DEFAULT'}
for _name, _spec in CONTRACT['tables'].items():
    _table = Base.metadata.tables[_name]
    for _key, _constraint in _spec['constraints'].items():
        if _constraint['kind'] == 'f':
            _table.append_constraint(ForeignKeyConstraint(_constraint['columns'],
                [_constraint['target'] + '.' + col for col in _constraint['target_columns']], name=_key,
                ondelete=_actions[_constraint['on_delete']], onupdate=_actions[_constraint['on_update']]))
        elif _constraint['kind'] == 'u':
            _table.append_constraint(UniqueConstraint(*_constraint['columns'], name=_key))
        elif _constraint['kind'] == 'c':
            _definition = _constraint['definition']
            _table.append_constraint(CheckConstraint(_definition[len('CHECK ('):-1], name=_key))

def schema_table(name):
    return Base.metadata.tables[name]
