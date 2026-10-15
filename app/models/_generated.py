# Generated mappings for SQL tables without a hand-written domain model.

from app.core.database import Base

from ._schema import schema_table

class ApiUsageMetric(Base):
    __table__ = schema_table('api_usage_metrics')

class AuditLog(Base):
    __table__ = schema_table('audit_logs')

class NotificationPreference(Base):
    __table__ = schema_table('notification_preferences')

class PropertyPhoto(Base):
    __table__ = schema_table('property_photos')

class RecurringAssessment(Base):
    __table__ = schema_table('recurring_assessments')

class RecurringExceptionEvent(Base):
    __table__ = schema_table('recurring_exception_events')

class RecurringException(Base):
    __table__ = schema_table('recurring_exceptions')

class RecurringOccurrence(Base):
    __table__ = schema_table('recurring_occurrences')

class RecurringScheduleRevision(Base):
    __table__ = schema_table('recurring_schedule_revisions')

class SubscriptionBillingEvent(Base):
    __table__ = schema_table('subscription_billing_events')

class SurveyResponse(Base):
    __table__ = schema_table('survey_responses')

class Survey(Base):
    __table__ = schema_table('surveys')
