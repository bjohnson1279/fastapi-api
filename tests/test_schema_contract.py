"""Storage compatibility checks; no application database writes or SQLite DDL."""
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers
from app.models._schema import CONTRACT
from app.core.database import Base
from app.models.all_models import User

def test_all_tables_and_columns_match_sql_contract():
    configure_mappers()
    assert set(Base.metadata.tables) == set(CONTRACT['tables'])
    assert {mapper.local_table.name for mapper in Base.registry.mappers} == set(CONTRACT['tables'])
    for name, spec in CONTRACT['tables'].items():
        table = Base.metadata.tables[name]
        assert set(table.columns.keys()) == set(spec['columns']), name
        for column, expected in spec['columns'].items():
            actual = table.columns[column]
            typ = str(actual.type.compile(dialect=postgresql.dialect())).lower().replace('varchar(', 'character varying(').replace(', ', ',')
            assert typ == expected['type'], (name, column, typ)
            assert actual.nullable == expected['nullable'], (name, column)
            assert (str(actual.server_default.arg) if actual.server_default else None) == expected['default'], (name, column)
        primary = next(c['columns'] for c in spec['constraints'].values() if c['kind'] == 'p')
        assert list(table.primary_key.columns.keys()) == primary
        foreign = {c.name: c for c in table.foreign_key_constraints}
        for key, constraint in spec['constraints'].items():
            if constraint['kind'] == 'f':
                assert list(foreign[key].column_keys) == constraint['columns']
                assert [element.target_fullname for element in foreign[key].elements] == [constraint['target'] + '.' + col for col in constraint['target_columns']]
            if constraint['kind'] == 'u':
                assert any(c.name == key and set(c.columns.keys()) == set(constraint['columns']) for c in table.constraints)

def test_native_enum_values_and_profile_cardinality_match_sql():
    for table in Base.metadata.tables.values():
        for column in table.columns:
            if getattr(column.type, 'name', None) in CONTRACT['enums']:
                assert column.type.enums == CONTRACT['enums'][column.type.name]['values']
    assert User.technician.property.uselist is True
    assert User.customer.property.uselist is True
