
import cv2
import math
import socket
from sqlalchemy.orm import Session
from users.models import User, Client
from clinics.models import Clinic
from auth.database import SessionLocal
from .models import Mesh, MeshParam, Scan, ScanParam, Video
from users.utils import get_client_user_entry
from workers.Jobs import ScanJob

def get_video_frames(video_path, nth):
    cap = cv2.VideoCapture(video_path)
    
    if not cap.isOpened():
        print("Error: Could not open video.")
        return None
        
    total_frames = int(math.ceil((cap.get(cv2.CAP_PROP_FRAME_COUNT)) / nth))
    cap.release()
    
    return int(total_frames)

def get_client_and_clinic_information(db: Session, client_id: int|None, clinic_id: int|None, current_user: User):
    current_clinic = None
    current_client = None
    # is user a staff or owner of a clinic
    if clinic_id:
        for clinic in current_user.clinics:
            if clinic.id == clinic_id:
                current_clinic = clinic
            
    if client_id and current_clinic:
        for client in current_clinic.clients:
            if client.id == client_id:
                current_client = client
                client = get_client_user_entry(db, client.id)

    return current_client, current_clinic

def get_video_from_id(db: Session, video_id, user: User, clinic: Clinic | None):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        return None
    if video.user == user or video.clinic == clinic:
        return video
    else:
        print("User or clinic doesnt own this video")
        return None



    

def conevert_scan_job_into_orm(db: Session, scan_job: ScanJob, user: User, clinic: Clinic | None, video: Video, client: Client | None = None):
    scan_params = ScanParam(
        user_name=scan_job.user_name,
        file_name=scan_job.file_name,
        file_path=scan_job.file_path,
        max_distance=scan_job.max_distance,
        frame_interval=scan_job.frame_interval,
        max_num_feats=scan_job.max_num_feats,
        peak_thresh=scan_job.peak_thresh,
        estimate_shape=scan_job.estimate_shape,
        domain_pooling=scan_job.domain_pooling,
        depth=scan_job.depth,
        frame_count=scan_job.frame_count,
        use_gpu=scan_job.use_gpu
    )
    scan = Scan(
        name=scan_job.out_name,
        video=video,
        params=scan_params,
        user=user,
        clinic=clinic,
        client=client,
    )

    db.add(scan_params)
    db.add(scan)
    db.commit()
    db.refresh(scan)
    return scan


def save_mesh_for_scan(scan_id: int, name: str, mesh_path: str, pw: float | None, trim: float | None):
    db = SessionLocal()
    try:
        scan = db.get(Scan, scan_id)
        if scan is None:
            print(f"No scan {scan_id} to attach mesh {name}")
            return

        owner = db.query(Scan).filter(Scan.mesh_path == mesh_path).one_or_none()
        if owner is not None:
            scan = owner

        mesh = db.query(Mesh).filter(Mesh.scan_id == scan.id).one_or_none()
        if mesh is None:
            mesh = Mesh(name=name, scan=scan)
            mesh.params = MeshParam(
                mesh_name=name,
                mesh_path=mesh_path,
                pw=pw,
                trim=trim,
                out_name=name,
            )
            db.add(mesh)
        else:
            mesh.name = name
            if mesh.params is None:
                mesh.params = MeshParam(
                    mesh_name=name,
                    mesh_path=mesh_path,
                    pw=pw,
                    trim=trim,
                    out_name=name,
                )
            else:
                mesh.params.mesh_name = name
                mesh.params.mesh_path = mesh_path
                mesh.params.pw = pw
                mesh.params.trim = trim
                mesh.params.out_name = name

        scan.mesh_path = mesh_path
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    

