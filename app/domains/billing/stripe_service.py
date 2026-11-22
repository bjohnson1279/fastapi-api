from app.core.config import settings

try:
    import stripe
    stripe.api_key = getattr(settings, "STRIPE_SECRET_KEY", "")
except ImportError:
    stripe = None

class StripeService:
    @staticmethod
    def create_customer(email: str, name: str):
        return stripe.Customer.create(email=email, name=name)

    @staticmethod
    def create_payment_intent(amount: int, currency: str, customer_id: str):
        return stripe.PaymentIntent.create(
            amount=amount,
            currency=currency,
            customer=customer_id
        )

    @staticmethod
    def construct_event(payload: bytes, sig_header: str):
        return stripe.Webhook.construct_event(
            payload, sig_header, getattr(settings, "STRIPE_WEBHOOK_SECRET", "")
        )

    @staticmethod
    def charge_customer(customer_id: str, amount: int, currency: str = 'usd'):
        # For recurring auto-charge
        payment_methods = stripe.PaymentMethod.list(
            customer=customer_id,
            type="card",
        )
        if not payment_methods.data:
            raise ValueError("No payment methods found")
            
        return stripe.PaymentIntent.create(
            amount=amount,
            currency=currency,
            customer=customer_id,
            payment_method=payment_methods.data[0].id,
            off_session=True,
            confirm=True,
        )
