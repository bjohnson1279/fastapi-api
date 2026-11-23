import uuid
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.domains.comms.notification_service import NotificationService
from app.models.all_models import InventoryItem, PurchaseOrder, User


async def process_low_stock_inventory():
    print("Running low stock inventory cron...")
    svc = NotificationService()
    drafted = 0

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(InventoryItem))
        items = result.scalars().all()
        low_stock = [
            it
            for it in items
            if (getattr(it, "quantity", 0) or 0) <= (getattr(it, "minimum_threshold", 0) or 0)
        ]

        for item in low_stock:
            po_res = await db.execute(
                select(PurchaseOrder).where(
                    PurchaseOrder.item_id == item.id,
                    PurchaseOrder.status.in_(["draft", "ordered"]),
                )
            )
            existing_po = po_res.scalars().first()
            if not existing_po:
                suggested_qty = max((getattr(item, "minimum_threshold", 5) or 5) * 2, 10)
                po = PurchaseOrder(
                    id=uuid.uuid4(),
                    tenant_id=item.tenant_id,
                    item_id=item.id,
                    quantity=suggested_qty,
                    status="draft",
                )
                db.add(po)
                drafted += 1

                admin_res = await db.execute(
                    select(User).where(User.tenant_id == item.tenant_id, User.role == "SUPER_ADMIN")
                )
                for admin in admin_res.scalars().all():
                    svc.send_email(
                        admin.email,
                        f"Low Stock Alert: {item.name}",
                        f"The inventory for {item.name} (SKU: {item.sku}) has fallen to {item.quantity}. A draft purchase order for {suggested_qty} units has been created.",
                    )
                await db.commit()

    return {"checked": len(items), "low_stock": len(low_stock), "drafted_pos": drafted}
