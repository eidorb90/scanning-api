from pydantic import BaseModel, ConfigDict, PrivateAttr
from app.users.models import User, Client
from app.clinics.models import Clinic
from app.scanning.models import Video
from sqlalchemy.orm import Session


class ScanJob(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    video_id: int
    user_name: str
    file_name: str
    file_path: str
    frames_path: str
    sparse_path: str
    mesh_path: str
    mesh: bool
    max_distance: int
    frame_interval: int
    max_num_feats: int
    peak_thresh: float
    estimate_shape: bool
    domain_pooling: bool
    depth: int
    pw: float
    trim: float
    out_name: str
    frame_count: int
    use_gpu: bool
    base_dir: str
    scan_id: int | None = None
    user: User
    clinic: Clinic | None = None
    video: Video 
    client: Client | None = None
    leg:str

    _db: Session = PrivateAttr()