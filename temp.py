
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
