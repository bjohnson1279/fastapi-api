import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from app.models.all_models import (
    Property,
    Job,
    ChemicalApplicationLog,
    PropertyPestRiskScore,
)
from .climate_service import ClimateService


class PestRiskService:
    @staticmethod
    def get_seasonal_vector(month: int) -> Dict[str, Any]:
        """
        Determine seasonal pest vector and weather multiplier based on calendar month (1-12).
        """
        if 3 <= month <= 5:
            return {"vector": "SPRING_EMERGENCE", "factor": 1.25}
        elif 6 <= month <= 8:
            return {"vector": "SUMMER_PEAK", "factor": 1.35}
        elif 9 <= month <= 11:
            return {"vector": "FALL_NESTING", "factor": 1.10}
        else:
            return {"vector": "WINTER_DORMANCY", "factor": 0.75}

    @classmethod
    async def calculate_property_risk(
        cls,
        property_id: uuid.UUID,
        tenant_id: uuid.UUID,
        db: AsyncSession
    ) -> Dict[str, Any]:
        # 1. Fetch property
        prop_res = await db.execute(
            select(Property).where(Property.id == property_id)
        )
        prop = prop_res.scalar_one_or_none()
        if not prop:
            raise ValueError(f"Property {property_id} not found")

        # 2. Fetch latest chemical application log for property's jobs
        chem_res = await db.execute(
            select(ChemicalApplicationLog)
            .join(Job, ChemicalApplicationLog.job_id == Job.id)
            .where(Job.property_id == property_id)
            .order_by(desc(ChemicalApplicationLog.applied_at))
        )
        latest_log = chem_res.scalars().first()

        now = datetime.now(timezone.utc)
        days_since_treatment = 90
        chemical_name = "None logged (unprotected)"

        if latest_log and latest_log.applied_at:
            applied_at = latest_log.applied_at
            if applied_at.tzinfo is None:
                applied_at = applied_at.replace(tzinfo=timezone.utc)
            diff = (now - applied_at).days
            days_since_treatment = max(1, diff)
            if latest_log.chemical_name:
                chemical_name = latest_log.chemical_name

        # 3. Chemical decay factor (half-life model)
        if days_since_treatment <= 25:
            chemical_decay_factor = 0.35
        elif days_since_treatment <= 50:
            chemical_decay_factor = 0.70
        elif days_since_treatment <= 75:
            chemical_decay_factor = 1.20
        else:
            chemical_decay_factor = 1.55

        lat = float(prop.lat) if prop.lat is not None else 39.7817
        lng = float(prop.lng) if prop.lng is not None else -89.6501

        # 4. Live Climate API integration & Seasonal vector
        current_month = now.month
        seasonal = cls.get_seasonal_vector(current_month)
        seasonal_vector = seasonal["vector"]
        seasonal_factor = seasonal["factor"]

        climate = await ClimateService.get_climate_data(lat, lng)

        weather_factor = seasonal_factor
        weather_summary = f"Live Climate ({climate['source']}): {climate['temperature']:.1f}°F, {climate['relativeHumidity']:.0f}% humidity, {climate['conditionSummary']}"

        if climate["relativeHumidity"] >= 70:
            weather_factor *= 1.18
            weather_summary += " | High humidity accelerating pest emergence"
        elif climate["relativeHumidity"] <= 35:
            weather_factor *= 1.05
            weather_summary += " | Low humidity driving pests to indoor water sources"

        if climate["temperature"] >= 85:
            weather_factor *= 1.22
            weather_summary += " | High heat index driving subterranean swarming"
        elif climate["temperature"] <= 50:
            weather_factor *= 1.15
            weather_summary += " | Low outdoor temp driving rodent/roach intrusion"
        else:
            weather_factor *= 1.10

        if climate["precipitation"] >= 0.20:
            chemical_decay_factor *= 1.25
            weather_summary += f" | Rainfall ({climate['precipitation']:.2f} in) degrading exterior barrier"

        # 5. Target pest & severity
        primary_target_pest = "Carpenter Ants"
        pest_base_risk = 35

        if latest_log and latest_log.target_pests and isinstance(latest_log.target_pests, list) and len(latest_log.target_pests) > 0:
            primary_target_pest = str(latest_log.target_pests[0])

        pest_upper = primary_target_pest.upper()
        if "TERMITE" in pest_upper:
            pest_base_risk = 48
            primary_target_pest = "Subterranean Termites"
        elif "ROACH" in pest_upper or "COCKROACH" in pest_upper:
            pest_base_risk = 38
            primary_target_pest = "German Cockroaches"
        elif "RODENT" in pest_upper or "MOUSE" in pest_upper or "RAT" in pest_upper:
            pest_base_risk = 42
            primary_target_pest = "Rodents (Mice/Rats)"
        elif "WASP" in pest_upper or "HORNET" in pest_upper:
            pest_base_risk = 30
            primary_target_pest = "Paper Wasps"

        # 6. Overall risk score calculation (15 - 98)
        raw_score = (pest_base_risk * chemical_decay_factor * weather_factor)
        overall_risk_score = min(98, max(15, round(raw_score)))

        resurgence_probability = min(99.0, round(float(overall_risk_score * 0.94), 2))
        days_to_projected_resurgence = max(4, round((100 - overall_risk_score) * 0.55))

        if overall_risk_score >= 85:
            risk_level = "CRITICAL"
        elif overall_risk_score >= 70:
            risk_level = "HIGH"
        elif overall_risk_score >= 40:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        if overall_risk_score >= 70:
            recommended_treatment = f"Immediate Exterior Perimeter Barrier Re-Application ({chemical_name}) with crawlspace/void dusting."
        else:
            recommended_treatment = f"Routine preventative perimeter booster within the next {days_to_projected_resurgence} days."

        if "TERMITE" in pest_upper:
            upsell_recommendation = "Annual Termite Bait Station Monitoring & Sub-Slab Moisture Barrier Installation."
        else:
            upsell_recommendation = "Quarterly Interior/Exterior Pest Defense Bundle with Rodent Bait Station Upgrade."

        # 7. Record in property_pest_risk_scores table
        score_record = PropertyPestRiskScore(
            tenant_id=tenant_id,
            property_id=property_id,
            overall_risk_score=overall_risk_score,
            risk_level=risk_level,
            primary_target_pest=primary_target_pest,
            resurgence_probability=Decimal(str(resurgence_probability)),
            days_to_projected_resurgence=days_to_projected_resurgence,
            weather_risk_factor=Decimal(str(round(weather_factor, 2))),
            chemical_decay_factor=Decimal(str(round(chemical_decay_factor, 2))),
            seasonal_vector=seasonal_vector,
            recommended_treatment=recommended_treatment,
            upsell_recommendation=upsell_recommendation,
            calculated_at=now,
        )
        db.add(score_record)
        await db.commit()

        return {
            "propertyId": str(prop.id),
            "address": prop.address,
            "lat": lat,
            "lng": lng,
            "overallRiskScore": overall_risk_score,
            "riskLevel": risk_level,
            "primaryTargetPest": primary_target_pest,
            "resurgenceProbability": resurgence_probability,
            "daysToProjectedResurgence": days_to_projected_resurgence,
            "weatherRiskFactor": round(weather_factor, 2),
            "chemicalDecayFactor": round(chemical_decay_factor, 2),
            "seasonalVector": seasonal_vector,
            "recommendedTreatment": recommended_treatment,
            "upsellRecommendation": upsell_recommendation,
            "factors": {
                "daysSinceLastTreatment": days_since_treatment,
                "lastChemicalUsed": chemical_name,
                "weatherConditionSummary": weather_summary,
                "propertyVulnerability": "Standard perimeter",
                "temperature": climate["temperature"],
                "humidity": climate["relativeHumidity"],
                "precipitation": climate["precipitation"],
                "windSpeed": climate["windSpeed"],
                "climateSource": climate["source"],
            }
        }

    @classmethod
    async def get_heatmap_data(cls, tenant_id: uuid.UUID, db: AsyncSession) -> List[Dict[str, Any]]:
        props_res = await db.execute(
            select(Property).limit(100)
        )
        properties = props_res.scalars().all()

        heatmap_points = []
        for idx, p in enumerate(properties):
            # Check latest score
            score_res = await db.execute(
                select(PropertyPestRiskScore)
                .where(PropertyPestRiskScore.property_id == p.id)
                .order_by(desc(PropertyPestRiskScore.calculated_at))
            )
            score = score_res.scalars().first()

            if not score:
                calculated = await cls.calculate_property_risk(p.id, tenant_id, db)
                heatmap_points.append({
                    "propertyId": str(p.id),
                    "address": p.address,
                    "lat": calculated["lat"] or (39.7817 + (idx * 0.002)),
                    "lng": calculated["lng"] or (-89.6501 + (idx * 0.002)),
                    "overallRiskScore": calculated["overallRiskScore"],
                    "riskLevel": calculated["riskLevel"],
                    "primaryTargetPest": calculated["primaryTargetPest"],
                    "resurgenceProbability": calculated["resurgenceProbability"],
                    "daysToProjectedResurgence": calculated["daysToProjectedResurgence"],
                    "recommendedTreatment": calculated["recommendedTreatment"],
                    "upsellRecommendation": calculated["upsellRecommendation"],
                })
            else:
                lat = float(p.lat) if p.lat is not None else (39.7817 + (idx * 0.002))
                lng = float(p.lng) if p.lng is not None else (-89.6501 + (idx * 0.002))
                heatmap_points.append({
                    "propertyId": str(p.id),
                    "address": p.address,
                    "lat": lat,
                    "lng": lng,
                    "overallRiskScore": score.overall_risk_score,
                    "riskLevel": score.risk_level,
                    "primaryTargetPest": score.primary_target_pest,
                    "resurgenceProbability": float(score.resurgence_probability),
                    "daysToProjectedResurgence": score.days_to_projected_resurgence,
                    "recommendedTreatment": score.recommended_treatment,
                    "upsellRecommendation": score.upsell_recommendation,
                })

        return heatmap_points
