from pydantic import BaseModel
from sqlalchemy import Boolean, Column, Integer, String, DateTime, Float, ForeignKey, func
from sqlalchemy.orm import relationship
from app.auth.database import Base
from app.users.models import TimestampMixin


class ScanParams(BaseModel):
    video_id: int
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
    use_gpu: bool
    test: bool = False
    leg: str


class MeshParams(BaseModel):
    scan_name: str
    trim: float
    pw: float
    depth: int

class VideoInfo(BaseModel):
    dog_name: str
    breed: str
    body_part: str
    weight: int
    age: int
    condition: str
    activity_level: int


class Scan(Base, TimestampMixin):
    """Base scan table (shared data)."""
    __tablename__ = "scans"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(100), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    user = relationship("User", back_populates="user_scans")
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True, index=True)
    clinic = relationship("Clinic", back_populates="clinic_scans")
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True, index=True)
    client = relationship("Client", back_populates="clinic_scans")
    video_id = Column(Integer, ForeignKey("video.id"), nullable=True, index=True)
    video = relationship("Video", back_populates="scans")

    ply_path = Column(String(500), unique=True)
    mesh_path = Column(String(500), unique=True)

    params = relationship(
        "ScanParam",
        back_populates="scan",
        uselist=False,
        cascade="all, delete-orphan",
    )

    # One-to-one with Mesh
    mesh = relationship(
        "Mesh",
        back_populates="scan",
        uselist=False,
        cascade="all, delete-orphan",
    )

class Video(Base, TimestampMixin):
    __tablename__ = "video"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name = Column(String(100), unique=True, index=True)
    path = Column(String(500), unique=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    user = relationship("User", back_populates="user_videos")
    clinic_id = Column(Integer, ForeignKey("clinics.id"), nullable=True, index=True)
    clinic = relationship("Clinic", back_populates="clinic_videos")
    scans = relationship("Scan", back_populates="video")

    dog_name = Column(String(30), nullable=True)
    breed = Column(String(50), nullable=True)
    body_part = Column(String(50), nullable=True)
    weight = Column(Integer, nullable=True)
    age = Column(Integer, nullable=True)
    condition = Column(String(200), nullable=True)
    activity_level = Column(Integer, nullable=True)



class ScanParam(Base, TimestampMixin):
    __tablename__ = "scanparams"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), unique=True, nullable=False)

    user_name = Column(String(50), index=True)
    file_name = Column(String(255), index=True)
    file_path = Column(String(500))
    ply_dir = Column(String(500), unique=True)
    max_distance = Column(Integer)
    frame_interval = Column(Integer)
    max_num_feats = Column(Integer)
    peak_thresh = Column(Float)
    estimate_shape = Column(Boolean, default=False)
    domain_pooling = Column(Boolean, default=False)
    depth = Column(Integer)
    frame_count = Column(Integer)
    use_gpu = Column(Boolean, default=False)

    scan = relationship("Scan", back_populates="params")


class Mesh(Base, TimestampMixin):
    __tablename__ = "meshes"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, index=True)

    # Link back to Scan
    scan_id = Column(Integer, ForeignKey("scans.id"), unique=True, nullable=False)
    scan = relationship("Scan", back_populates="mesh")
    @property
    def user(self):
        return self.scan.user if self.scan else None

    @property
    def clinic(self):
        return self.scan.clinic if self.scan else None


    params = relationship(
        "MeshParam",
        back_populates="mesh",
        uselist=False,
        cascade="all, delete-orphan",
    )


class MeshParam(Base, TimestampMixin):
    __tablename__ = "meshparams"

    id = Column(Integer, primary_key=True, index=True)
    mesh_id = Column(Integer, ForeignKey("meshes.id"), unique=True, nullable=False)

    mesh_name = Column(String(255), index=True)
    mesh_path = Column(String(500), unique=True)
    pw = Column(Float)
    trim = Column(Float)
    out_name = Column(String(100))

    mesh = relationship("Mesh", back_populates="params")


