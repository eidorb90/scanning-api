from fastapi import APIRouter, Depends, HTTPException, status, File, UploadFile, Form
from app.workers.Jobs import ScanJob
from app.basics.Queue import ScanQueue
from pathlib import Path

from fastapi.responses import FileResponse, HTMLResponse
from app.auth.dependencies import get_current_user, get_db
import shutil
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import or_
from sqlalchemy.orm import Session
from app.users.models import User
from app.clinics.models import Clinic

from .models import VideoInfo, ScanParams, MeshParams, Video, Scan, Mesh
from .utils import get_video_frames, get_client_and_clinic_information, get_video_from_id, conevert_scan_job_into_orm, save_mesh_for_scan
from app.users.utils import get_client_user_entry
from app.scanning.DogColmap import DogColmap
import os
from html import escape
import open3d as o3d

UPLOAD_DIR = os.getenv("UPLOAD_DIR", "uploaded_videos")


SCANJOB_QUEUE = ScanQueue()
NON_PRIORITY_QUEUE = ScanQueue()

router = APIRouter()

def require_clinic_access(user: User, clinic_id: int | None, resource: str) -> None:
    # Personal pages do not send a clinic. An id is only a Clinic object, so compare ids.
    if clinic_id is None:
        return
    allowed_ids = {clinic.id for clinic in user.clinics}
    allowed_ids.update(clinic.id for clinic in user.staff_clinics)
    if clinic_id not in allowed_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"User cannot access {resource} for this clinic.",
        )


# TODO this route is creating a /{basedir}/{username}/ply folder that isnt needed
@router.post("/upload-video/", status_code=status.HTTP_201_CREATED)
async def upload_video(db: Session = Depends(get_db), clinic_id: None | int = None, client_id: int | None = None, current_user: User = Depends(get_current_user), file: UploadFile = File(...)):
    print("Trying to upload video")
    username = current_user.username

    current_client, current_clinic = get_client_and_clinic_information(db, client_id, clinic_id, current_user)

    if file.content_type is None:
        return
    if not file.content_type.startswith("video/"):
        print("ERROR UPLOADING FILE: File provided is not a valid video format.")
        return
    

    if current_clinic and current_client: # This means its a clinic scan
        file_path = os.path.join(f"{UPLOAD_DIR}/clinics/{clinic.name}/{client.name}/{file.filename}", file.filename) # type: ignore

    else: # This means its a user scan
        file_path = os.path.join(f"{UPLOAD_DIR}/users/{username}/{file.filename}", file.filename) # type: ignore


    os.makedirs(f"{UPLOAD_DIR}/users/{username}/{file.filename}", exist_ok=True)
    file_name = file.filename
    html_string = f"""
    <div class="alert alert-ok" role="status"><p>Uploaded {escape(str(file.filename))}.</p></div>
    """ 
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        html_string = f"""
                <div class="alert alert-bad" role="alert"><p>Could not upload that video. {escape(str(e))}</p></div>
                """
 
    finally:
        await file.close()

    target_user = current_user
    if current_client:
        linked_user = get_client_user_entry(db, current_client.id)
        if linked_user:
            target_user = linked_user
    # Save video 
    video = Video(name=file_name, path=file_path, user=target_user, clinic=current_clinic)
    db.add(video)
    db.commit()

    return HTMLResponse(html_string)

@router.post("/start-scan/")
async def start_scan(client_id: int | None = None, clinic_id: int | None = None, db: Session = Depends(get_db), scan_params: ScanParams = Form(), current_user: User = Depends(get_current_user)):
    try:
        client, clinic = get_client_and_clinic_information(db, client_id, clinic_id, current_user) 
        target_user = current_user

        if client and clinic:
            base_dir = f"{UPLOAD_DIR}/clinics/{clinic.name}"
            linked_user = get_client_user_entry(db, client.id)
            if linked_user:
                target_user = linked_user
        else:
            base_dir = f"{UPLOAD_DIR}/users"


        video = get_video_from_id(db, int(scan_params.video_id), current_user, clinic) 
        if video is None:
            raise HTTPException(status_code=404, detail="Video with this id was not found or you dont own it")

        out_name = scan_params.out_name.strip()
        if not out_name:
            return HTMLResponse("""
            <div class="alert alert-bad" role="alert"><p>Enter an output name.</p></div>
            """)
        existing_scan = db.query(Scan).filter(Scan.user_id == target_user.id, Scan.name == out_name).first()
        if existing_scan:
            return HTMLResponse(f"""
            <div class="alert alert-bad" role="alert"><p>A scan named {escape(out_name)} already exists.</p></div>
            """)

        frames_path = f"{base_dir}/{video.user.username}/{video.name}/out/frames"
        sparse_path = f"{base_dir}/{video.user.username}/{video.name}/out"
        mesh_path = f"{base_dir}/{video.user.username}/mesh/"
        file_path = video.path
        use_gpu = scan_params.use_gpu

        frame_count = get_video_frames(video.path, scan_params.frame_interval)
        new_scan_job = ScanJob(
            out_name = out_name,
            mesh = scan_params.mesh,
            max_distance = scan_params.max_distance,
            frame_interval = scan_params.frame_interval,
            max_num_feats = scan_params.max_num_feats,
            peak_thresh = scan_params.peak_thresh,
            estimate_shape = scan_params.estimate_shape,
            domain_pooling = scan_params.domain_pooling,
            depth = scan_params.depth,
            pw = scan_params.pw,
            trim = scan_params.trim,
            user_name=str(video.user.username),
            file_name=video.name,
            file_path=file_path,
            frames_path=frames_path,
            sparse_path=sparse_path,
            mesh_path=mesh_path,
            frame_count=int(frame_count), # type: ignore
            use_gpu=use_gpu,
            base_dir=base_dir,
            video_id=video.id,
            user=target_user,
            clinic=clinic,
            video=video,
            client=client,
            leg=scan_params.leg
        )

        new_scan_job._db = db
     
        if scan_params.test:
            frame_intervals = [8, 10, 12, 13, 15, 17]
            max_features   = [10000, 120000]
            peak_thresholds = [0.0001, 0.001, 0.01, 0.1]

            for interval in frame_intervals:
                for feats in max_features:
                    for thresh in peak_thresholds:
                        name = f"{video.name}-{interval}-{thresh}-{feats}"

                        frames_path = f"{base_dir}/{video.user.username}/{name}/out/frames"
                        sparse_path = f"{base_dir}/{video.user.username}/{name}/out"
                        mesh_path   = f"{base_dir}/{video.user.username}/mesh/"

                        frame_count = get_video_frames(video.path, interval)

                        new_scan_job = ScanJob(
                            out_name=name   ,
                            mesh=scan_params.mesh,
                            max_distance=scan_params.max_distance,
                            frame_interval=interval,
                            max_num_feats=feats,
                            peak_thresh=thresh,
                            estimate_shape=scan_params.estimate_shape,
                            domain_pooling=scan_params.domain_pooling,
                            depth=scan_params.depth,
                            pw=scan_params.pw,
                            trim=scan_params.trim,
                            user_name=str(video.user.username),
                            file_name=name,                    # must match the directory name
                            file_path=video.path,
                            frames_path=frames_path,
                            sparse_path=sparse_path,
                            mesh_path=mesh_path,
                            frame_count=int(frame_count),
                            use_gpu=use_gpu,
                            base_dir=base_dir,
                            video_id=video.id,
                            user=target_user,
                            clinic=clinic,
                            video=video,
                            client=client,
                            leg=scan_params.leg
                        )
                        new_scan_job._db = db

                        print(f"Added test job → {name}")
                        NON_PRIORITY_QUEUE.enqueue(new_scan_job)
        else:
            SCANJOB_QUEUE.enqueue(new_scan_job)

        return HTMLResponse(f"""
            <div class="alert alert-ok" role="status">
            <p>You are position {SCANJOB_QUEUE.length()} in the queue.</p>
            <p>Estimated wait is {SCANJOB_QUEUE.estimated_wait(SCANJOB_QUEUE.length())} minutes.</p>
            <p>Taking you to the video info page in 3 seconds...</p>
            </div>
            <script>
            setTimeout(() => window.location.assign("/video-input/?video_id={int(video.id)}"), 3000);
            </script>
            """)
    except Exception as e:
        return HTMLResponse(f"""
        <div class="alert alert-bad" role="alert"><p>Could not start that scan. {escape(str(e))}</p></div>
        """)

@router.get("/download-scan/")
async def download_scan(file_name: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    scan = db.query(Scan).filter(Scan.name==file_name).first()
    #ply_dir = (Path(UPLOAD_DIR) / "users" / user_name / "ply").resolve()
    if scan:
        ply_dir = scan.params.ply_dir
    else:
        raise HTTPException(status_code=404, detail="Scan not found with that file name")

    path = (ply_dir / f"{file_name}.ply")
    if ply_dir not in path.parents or not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan not found")
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)

@router.get("/download-mesh/")
async def download_mesh(
    mesh_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    mesh = db.query(Mesh).filter(Mesh.name == mesh_name).first()
    if not mesh:
        raise HTTPException(status_code=404, detail="Mesh not found with that name")

    src_path = Path(mesh.params.mesh_path)
    try:
        src_path = src_path.resolve(strict=True)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Mesh file not found")

    if not src_path.is_file():
        raise HTTPException(status_code=404, detail="Mesh file not found")

    stl_path = src_path.with_suffix(".stl")

    if not stl_path.exists() or stl_path.stat().st_mtime < src_path.stat().st_mtime:
        try:
            o3d_mesh = o3d.io.read_triangle_mesh(str(src_path))
            if o3d_mesh.is_empty():
                raise HTTPException(status_code=422, detail="Failed to load mesh")

            if not o3d_mesh.has_vertex_normals():
                o3d_mesh.compute_vertex_normals()

            success = o3d.io.write_triangle_mesh(str(stl_path), o3d_mesh)
            if not success:
                raise HTTPException(status_code=500, detail="Failed to write STL")
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Mesh conversion failed: {e}")

    return FileResponse(
        path=stl_path,
        media_type="model/stl",        
        filename=stl_path.name,
    )

@router.get("/get-scans/", response_class=HTMLResponse)
async def get_scans(db: Session = Depends(get_db), user: User = Depends(get_current_user), clinic_id: int|None = None):

    user_scans = db.query(Scan).filter(Scan.user_id == user.id).all()
    clinic = db.query(Clinic).filter(Clinic.id == clinic_id).first() if clinic_id is not None else None
    clinic_scans = None
    require_clinic_access(user, clinic_id, "scans")
    if clinic:
        clinic_scans = db.query(Scan).filter(Scan.clinic == clinic).all()


    if not user_scans and not clinic_scans:
        return HTMLResponse("<p class=\"empty\">You don't have any scans yet</p>")
     
    items = "".join(
        "<li class=\"row\">"
        f"<span class=\"row-name\">{escape(scan.name)}</span>" # type: ignore
        f"<a href=\"/view-scan/?scan_name={escape(scan.name)}\">View</a>" # type: ignore
        "</li>"
        for scan in user_scans
    )


    if clinic_scans:
        items += "".join(
        "<li class=\"row\">"
        f"<span class=\"row-name\">{escape(scan.name)}</span>" # type: ignore
        f"<a href=\"/view-scan/?scan_name={escape(scan.file_name)}\">View</a>" # type: ignore
        "</li>"
        for scan in clinic_scans
        )

    return HTMLResponse("<ul class=\"rows\">" + items + "</ul>")

@router.get("/get-uploaded-videos/", response_class=HTMLResponse)
async def get_uploaded_videos(db: Session = Depends(get_db), user: User = Depends(get_current_user), options: bool=False, clinic_id: int|None = None):    
    user_videos = db.query(Video).filter(Video.user == user).all()
    clinic = db.query(Clinic).filter(Clinic.id == clinic_id).first() if clinic_id is not None else None
    require_clinic_access(user, clinic_id, "videos")
    clinic_videos = None
    if clinic:
        clinic_videos = db.query(Video).filter(Video.clinic == clinic).all()

    if options:
        items = "".join(
            f"<option value=\"{escape(str(video.id))}\">{escape(str(video.name))}</option>"
            for video in user_videos
        )        
        if clinic_videos:
            items += "".join(
                f"<option value=\"{escape(str(video.id))}\">{escape(str(video.name))}</option>"
                for video in clinic_videos
            )
        html = items
    else:
        items = "".join(
            f"<li class=\"row\"><span class=\"row-name\">{escape(str(video.name))}</span><a href='/video-input/?video_id={escape(str(video.id))}'>Add Video Info</a></li>"
            for video in user_videos
        )        
        if clinic_videos:
            items += "".join(
                f"<li class=\"row\"><span class=\"row-name\">{escape(str(video.name))}</span></li>"
                for video in clinic_videos
            )

        html = "<ul class=\"rows\">" + items + "</ul>"
    print(html)
    return HTMLResponse(html)

@router.get("/get-meshes/", response_class=HTMLResponse)
async def get_meshes(db: Session = Depends(get_db), user: User = Depends(get_current_user), clinic_id: int|None = None):
    user_meshes = db.query(Mesh).join(Scan, Mesh.scan_id == Scan.id).filter(Scan.user_id == user.id).all()
    clinic = db.query(Clinic).filter(Clinic.id == clinic_id).first() if clinic_id is not None else None
    require_clinic_access(user, clinic_id, "meshes")

    clinic_meshes = None
    if clinic:
        clinic_meshes = db.query(Mesh).join(Scan, Mesh.scan_id == Scan.id).filter(Scan.clinic_id == clinic.id).all()


    if not user_meshes:
        return HTMLResponse("<p class=\"empty\">You don't have any meshes yet</p>")

    items = "".join(
        "<li class=\"row\">"
        f"<span class=\"row-name\">{escape(str(mesh.name))}</span>"
        f"<a href=\"/view-mesh/?mesh_name={escape(str(mesh.name))}\">View</a>"
        "</li>"
        for mesh in user_meshes
    )    
    if clinic_meshes:
        items += "".join(
            "<li class=\"row\">"
            f"<span class=\"row-name\">{escape(str(mesh.name))}</span>"
            f"<a href=\"/view-mesh/?mesh_name={escape(str(mesh.name))}\">View</a>"
            "</li>"
            for mesh in clinic_meshes
        )
    return HTMLResponse("<ul class=\"rows\">" + items + "</ul>")

@router.post("/mesh-scan/", response_class=HTMLResponse)
async def mesh_scan(db: Session = Depends(get_db), mesh_params: MeshParams = Form(), current_user: User = Depends(get_current_user)):
    try:
        allowed_clinic_ids = {clinic.id for clinic in current_user.clinics}
        allowed_clinic_ids.update(clinic.id for clinic in current_user.staff_clinics)
        scan = (
            db.query(Scan)
            .filter(
                Scan.name == mesh_params.scan_name,
                or_(Scan.user_id == current_user.id, Scan.clinic_id.in_(allowed_clinic_ids)),
            )
            .order_by(Scan.id.desc())
            .first()
        )
        if not scan:
            raise HTTPException(404, detail="Scan with this name not found")

        dc = DogColmap("", current_user.username, "", "", "", "", "", "", "", UPLOAD_DIR)
        trim = mesh_params.trim
        pw = mesh_params.pw
        depth = mesh_params.depth
        dc.set_trim(trim)
        dc.set_pw(pw)
        dc.set_depth(depth)


        ply_path = scan.ply_path or f"{UPLOAD_DIR}/users/{current_user.username}/ply/{scan.name}.ply"
        mesh_file = scan.mesh_path or f"{UPLOAD_DIR}/users/{current_user.username}/mesh/{scan.name}.ply"
        if not os.path.isfile(ply_path):
            return HTMLResponse(f"""
            <div class="alert alert-bad" role="alert"><p>No point cloud found for {escape(scan.name)}.</p></div>
            """)
        os.makedirs(os.path.dirname(mesh_file), exist_ok=True)
        dc.mesh_poisson(ply_path, mesh_file)
        save_mesh_for_scan(db, scan.id, scan.name, str(mesh_file), pw, trim)
        return HTMLResponse(f"""
            <div class="alert alert-ok" role="status"><p>Mesh saved.</p></div>
            """)
    except Exception as e:
        return HTMLResponse(f"""
                    <div class="alert alert-bad" role="alert"><p>Could not mesh that scan. {escape(str(e))}</p></div>
                    """)

@router.delete("/delete-scan/", response_class=HTMLResponse)
async def delete_scan(scan_name: str, db: Session = Depends(get_db),  current_user: User = Depends(get_current_user)):
    try:
        scan_to_remove = db.query(Scan).filter(Scan.user_id == current_user.id, Scan.name==scan_name).first()

        if not scan_to_remove:
            raise HTTPException(status_code=404, detail="You dont have a scan with this name")
        
        # THIS IS A BANDAID TODO FIX THIS ply_paths are being saved as non in the database
        scan_to_remove_path =  f"{UPLOAD_DIR}/users/{current_user.username}/ply/{scan_name}.ply"

        os.remove(scan_to_remove_path)

        db.delete(scan_to_remove)
        db.commit()

        return HTMLResponse(f"""
            <div class="alert alert-ok" role="status"><p>Deleted {escape(scan_name)}.</p></div>
            """)
    except Exception as e:
        return HTMLResponse(f"""
            <div class="alert alert-bad" role="alert"><p>Could not delete that scan. {escape(str(e))}</p></div>
            """)
    
@router.delete("/delete-mesh/", response_class=HTMLResponse)
async def delete_mesh(mesh_name: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        name = Path(mesh_name).name
        if name.endswith(".ply"):
            name = name[:-4]
        mesh_file = Path(UPLOAD_DIR) / "users" / current_user.username / "mesh" / f"{name}.ply"
        if mesh_file.is_file():
            mesh_file.unlink()

        meshes = (
            db.query(Mesh)
            .join(Scan, Mesh.scan_id == Scan.id)
            .filter(Scan.user_id == current_user.id, Mesh.name == name)
            .all()
        )
        if not mesh_file.exists() and not meshes:
            raise FileNotFoundError(mesh_file)
        for mesh in meshes:
            if mesh.scan is not None and mesh.scan.mesh_path == str(mesh_file):
                mesh.scan.mesh_path = None
            db.delete(mesh)
        db.commit()

        return HTMLResponse(f"""
            <div class="alert alert-ok" role="status"><p>Deleted {escape(name)}.</p></div>
            """)
    except Exception as e:
        return HTMLResponse(f"""
            <div class="alert alert-bad" role="alert"><p>Could not delete that mesh. {escape(str(e))}</p></div>
            """)

@router.post("/update-video/")
async def update_video(user: User = Depends(get_current_user), db: Session = Depends(get_db), video_info: VideoInfo = Form(), video_id: int|None = None):
    try:
        if not video_id:
            raise HTTPException(status_code=403, detail="No video id provided")
        
        video = db.query(Video).filter(Video.id==video_id).first()

        if not video:
            raise HTTPException(status_code=403, detail="Video with this id not found")

        if video.user_id != user.id: # type: ignore
            raise HTTPException(status_code=401, detail="You are not the owner of this video")
        
        video.dog_name=video_info.dog_name
        video.breed=video_info.breed
        video.body_part=video_info.body_part
        video.weight=video_info.weight
        video.age=video_info.age
        video.condition=video_info.condition
        video.activity_level=video_info.activity_level

        db.add(video)
        db.commit()

        return HTMLResponse(f"""
        
                            <p>Successfully updated video info</p>
                            <p>Redirecting to your scans</p>
                            <script>
                            setTimeout(() => window.location.assign("/scans/"), 3000);
                            </script>
                            """)
    except Exception as e:
        return HTMLResponse(f"""<p>Could not change video info at this time. Please try again later</p>     
    """)



