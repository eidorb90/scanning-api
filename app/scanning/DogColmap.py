
import os
from pathlib import Path
import shutil
import numpy as np
import open3d as o3d
import pycolmap

from .Extract import extract


class DogColmap:
    def __init__(
        self,
        video_path,
        user_name,
        file_name,
        file_path,
        out_name,
        max_num_feats,
        peak_thresh,
        estimate_shape,
        domain_pooling,
        base_dir,
        leg,
        depth=9,
        pw=2.0,
        trim=5.0,
        frame_interval=8,
        max_distance=10,
        mesh=False,
        frames_dir="./vid/out",
        sparse_dir="./out_ply",
        mesh_dir="./out_mesh",
        use_gpu=False,
    
    ):
        self._video_path = video_path
        self._user_name = user_name
        self._file_name = file_name
        self._file_path = file_path
        self._out_name = out_name

        self._max_num_feats = max_num_feats
        self._peak_thresh =  peak_thresh
        self._estimate_shape = estimate_shape
        self._domain_pooling = domain_pooling

        self._depth = depth
        self._pw = pw
        self._trim = trim
        self._frame_interval = frame_interval
        self._max_distance = max_distance
        self._mesh = mesh

        self._frames_dir = Path(frames_dir)
        self._sparse_dir = Path(sparse_dir)
        self._mesh_dir = Path(mesh_dir)
        self._base_dir = Path(base_dir)

        self._leg = leg

        self._use_gpu = use_gpu

        # Output locations
        self._sparse_output_dir = self._sparse_dir / "sparse"
        print(self._sparse_output_dir)
        self._ply_path = self._sparse_output_dir / f"{self._out_name}.ply"
        self._mesh_path = self._mesh_dir / f"{self._out_name}.ply"

    def run(self):
        try:
            # Pass the directory that was given to the constructor
            extract(self._leg, self._video_path, self._frame_interval, output_dir=self._frames_dir)

            self._ply_path.parent.mkdir(parents=True, exist_ok=True)
            self._mesh_dir.mkdir(parents=True, exist_ok=True)

            self.reconstruct_dog()
            self.reconstruct_model()

            print(f"Sparse PLY saved: {self._ply_path}")
            self._move_ply()

            mesh_path = None
            if self._mesh:
                ply_for_mesh = self._base_dir / self._user_name / "ply" / f"{self._out_name}.ply"
                mesh_path = self.mesh_poisson(str(ply_for_mesh), self._mesh_path)

            return self._ply_path, mesh_path

        except Exception as e:
            print(f"Reconstruction failed: {e}")
            raise


    def _move_ply(self):
        try:
            source_path = (
                self._base_dir / self._user_name / self._file_name / "out" / "sparse" / f"{self._out_name}.ply"
            )
            destination_dir = self._base_dir / self._user_name / "ply"
            destination = destination_dir / f"{self._out_name}.ply"

            destination_dir.mkdir(parents=True, exist_ok=True)

            if destination.exists():
                destination.unlink()

            shutil.move(str(source_path), str(destination))
            print(f"Moved to {destination}")
        except Exception as e:
            print(e)

    def reconstruct_dog(self):
        self._sparse_dir.mkdir(parents=True, exist_ok=True)
        self._sparse_output_dir.mkdir(parents=True, exist_ok=True)

        database_path = self._sparse_dir / "database.db"

        extraction_opts = pycolmap.FeatureExtractionOptions()
        extraction_opts.sift.max_num_features = self._max_num_feats
        extraction_opts.sift.peak_threshold = self._peak_thresh
        extraction_opts.sift.estimate_affine_shape = self._estimate_shape
        extraction_opts.sift.domain_size_pooling = self._domain_pooling
        device = pycolmap.Device.cpu
        
        
        if self._use_gpu:
            extraction_opts.use_gpu = True
            extraction_opts.sift.domain_size_pooling = False
            extraction_opts.sift.estimate_affine_shape = False
            device = pycolmap.Device.cuda

        pycolmap.extract_features(
            database_path,
            self._frames_dir,
            extraction_options=extraction_opts,
            device=device,
        )

        print("Running sequential matching...")

        pycolmap.match_sequential(
            database_path,
            pairing_options=pycolmap.SequentialPairingOptions(overlap=15),
            device=device,
        )

        with pycolmap.Database.open(database_path) as db:
            num_matches = db.num_matches()
            print(f"Number of matched pairs: {num_matches}")

            if num_matches == 0:
                print("Sequential produced 0 matches, trying exhaustive...")
                pycolmap.match_exhaustive(
                    database_path,
                    device=device,
                )
                print(f"After exhaustive: {db.num_matches()} matched pairs")

        maps = pycolmap.incremental_mapping(
            database_path,
            self._frames_dir,
            self._sparse_output_dir,
            options={
                "min_num_matches": 15,
                "multiple_models": False,
                "ba_use_gpu": False,
            },
        )

        if not maps or 0 not in maps:
            raise RuntimeError("Sparse reconstruction failed")

        maps[0].write(self._sparse_output_dir)

        return maps[0]

    def reconstruct_model(self):
        rec = pycolmap.Reconstruction(
            self._sparse_output_dir / "0"
        )

        points_to_delete = []

        for point_id, point in rec.points3D.items():
            distance = np.linalg.norm(point.xyz)

            if distance > self._max_distance:
                points_to_delete.append(point_id)

        for point_id in points_to_delete:
            rec.delete_point3D(point_id)

        rec.export_PLY(str(self._ply_path))

        print(
            f"Filtered sparse points saved to: {self._ply_path}"
        )

        return self._ply_path

    def estimate_normals(self, ply_path):
        print("Estimating point normals using Open3D...")

        pcd = o3d.io.read_point_cloud(str(ply_path))

        if pcd.is_empty():
            raise RuntimeError(f"Point cloud is empty: {ply_path}")

        # Remove statistical outliers
        pcd, _ = pcd.remove_statistical_outlier(
            nb_neighbors=20,
            std_ratio=2.0,
        )

        if len(pcd.points) < 3:
            raise RuntimeError("Not enough points to estimate normals")

        pcd.estimate_normals(
            search_param=o3d.geometry.KDTreeSearchParamHybrid(
                radius=0.5,
                max_nn=50,
            )
        )

        pcd.orient_normals_consistent_tangent_plane(k=15)

        # Overwrite the original PLY, keeping its existing location
        success = o3d.io.write_point_cloud(
            str(ply_path),
            pcd,
        )

        if not success:
            raise RuntimeError("Failed to save point cloud normals")

        print("Point normals estimated successfully.")

        return ply_path

    def mesh_poisson(self, ply_path, mesh_path):
        # make ply copy
        copy_path = f"{str(ply_path)[:-3]}copy.ply"
        shutil.copyfile(ply_path, copy_path)

        ply_path = copy_path

        # Estimate normals on the original sparse PLY
        ready_ply = self.estimate_normals(ply_path)

        # Ensure mesh directory exists
        self._mesh_dir.mkdir(parents=True, exist_ok=True)

        poisson_options = pycolmap.PoissonMeshingOptions()
        poisson_options.depth = self._depth
        poisson_options.point_weight = self._pw
        poisson_options.trim = self._trim
        

        print(f"Running Poisson meshing on: {ready_ply}")

        pycolmap.poisson_meshing(
            str(ready_ply),
            str(mesh_path),
            options=poisson_options,
        )

        print(f"Final mesh saved to: {mesh_path}")
        # Delete copy
        os.remove(copy_path)

        return mesh_path

    def set_pw(self, pw):   
        self._pw = pw

    def set_trim(self,trim):
        self._trim  = trim
    
    def set_depth(self, depth):
        self._depth = depth