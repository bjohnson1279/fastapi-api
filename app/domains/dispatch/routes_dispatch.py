import math
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List
from uuid import UUID

from app.core.database import get_db
from app.models.all_models import Job
from app.models.all_models import Technician, TechStatus
from app.schemas.dispatch import OptimizeRouteRequest, EmergencyDispatchRequest

router = APIRouter(prefix="/dispatch", tags=["Dispatch"])

def get_distance(lat1, lon1, lat2, lon2):
    R = 3958.8
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) * math.sin(dlat / 2) +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) * math.sin(dlon / 2))
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def geocode_property(property_id: str):
    # Dummy geocoder for MVP
    length = len(str(property_id))
    return {
        "lat": 34.0522 + (length * 0.01),
        "lng": -118.2437 - (length * 0.01)
    }

@router.post("/optimize")
def optimize_route(req: OptimizeRouteRequest, db: Session = Depends(get_db)):
    jobs = db.query(Job).filter(Job.id.in_(req.job_ids)).all()
    
    if req.start_lat is None or req.start_lng is None:
        return jobs

    current_location = {"lat": req.start_lat, "lng": req.start_lng}
    unvisited = list(jobs)
    route = []

    while unvisited:
        nearest_idx = 0
        min_distance = float('inf')

        for i, job in enumerate(unvisited):
            coords = geocode_property(job.property_id)
            dist = get_distance(current_location["lat"], current_location["lng"], coords["lat"], coords["lng"])
            if dist < min_distance:
                min_distance = dist
                nearest_idx = i

        next_job = unvisited.pop(nearest_idx)
        route.append(next_job)
        
        next_coords = geocode_property(next_job.property_id)
        current_location = {"lat": next_coords["lat"], "lng": next_coords["lng"]}

    return route

@router.post("/emergency")
def emergency_dispatch(req: EmergencyDispatchRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    # Property is mocked for MVP
    prop_coords = geocode_property(req.property_id)

    technicians = db.query(Technician).filter(Technician.status == TechStatus.available).all()
    
    nearest_tech = None
    min_distance = float('inf')

    for tech in technicians:
        if tech.current_location_lat and tech.current_location_lng:
            dist = get_distance(prop_coords["lat"], prop_coords["lng"], float(tech.current_location_lat), float(tech.current_location_lng))
            if dist < min_distance:
                min_distance = dist
                nearest_tech = tech

    if not nearest_tech:
        raise HTTPException(status_code=404, detail="No available technicians found nearby")

    job = db.query(Job).filter(Job.id == req.job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    job.technician_id = nearest_tech.id
    job.status = "scheduled"
    db.commit()

    from app.domains.comms.event_bus import event_bus
    background_tasks.add_task(event_bus.broadcast, 'job_assigned', {
        'job_id': str(job.id),
        'technician_id': str(nearest_tech.id)
    })

    return {
        "message": f"Emergency dispatch assigned to {nearest_tech.id}",
        "technician_id": nearest_tech.id,
        "job_id": job.id,
        "distance": min_distance
    }

@router.post("/auto-schedule")
def auto_schedule(db: Session = Depends(get_db)):
    jobs = db.query(Job).filter(Job.technician_id == None, Job.status == "draft").all()
    techs = db.query(Technician).filter(Technician.status == TechStatus.available).all()
    schedule = []
    for i, job in enumerate(jobs):
        tech_id = techs[i % len(techs)].id if techs else None
        schedule.append({"jobId": job.id, "technicianId": tech_id, "estimatedDriveTimeMins": 15})
    return schedule

@router.post("/commit-schedule")
def commit_schedule(req: dict, db: Session = Depends(get_db)):
    for item in req.get("schedule", []):
        if item.get("technicianId"):
            job = db.query(Job).filter(Job.id == item["jobId"]).first()
            if job:
                job.technician_id = item["technicianId"]
                job.status = "scheduled"
    db.commit()
    return {"success": True}
