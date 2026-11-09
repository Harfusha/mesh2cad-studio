"""GPU-accelerated point cloud preprocessing, k-NN, normals, and curvature."""
from __future__ import annotations
import math
from typing import Tuple, Optional
import numpy as np
import torch

def get_torch_device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def gpu_pairwise_dist(x: torch.Tensor, y: torch.Tensor, chunk_cols: int = 2048) -> torch.Tensor:
    """Robust, tensor-core accelerated pairwise Euclidean distance on GPU without host instruction faults."""
    x_norm = (x**2).sum(dim=1, keepdim=True)
    if y.shape[0] <= chunk_cols:
        y_norm = (y**2).sum(dim=1, keepdim=True)
        dist_sq = (x_norm + y_norm.T - 2.0 * torch.matmul(x, y.T)).clamp(min=0.0)
        return torch.sqrt(dist_sq)

    dists = []
    for j in range(0, y.shape[0], chunk_cols):
        y_sub = y[j : j + chunk_cols]
        y_norm = (y_sub**2).sum(dim=1, keepdim=True)
        d_sq = (x_norm + y_norm.T - 2.0 * torch.matmul(x, y_sub.T)).clamp(min=0.0)
        dists.append(torch.sqrt(d_sq))
    return torch.cat(dists, dim=1)


class GPUPointCloud:
    def __init__(self, points: np.ndarray | torch.Tensor, device: Optional[torch.device] = None):
        if device is None:
            self.device = get_torch_device()
        else:
            self.device = device

        if isinstance(points, np.ndarray):
            self.points = torch.from_numpy(points.astype(np.float32)).to(self.device)
        else:
            self.points = points.to(device=self.device, dtype=torch.float32)

        self.normals: Optional[torch.Tensor] = None
        self.curvatures: Optional[torch.Tensor] = None

    def __len__(self) -> int:
        return len(self.points)

    def cpu_points(self) -> np.ndarray:
        return self.points.detach().cpu().numpy()

    def cpu_normals(self) -> Optional[np.ndarray]:
        if self.normals is None:
            return None
        return self.normals.detach().cpu().numpy()

    def cpu_curvatures(self) -> Optional[np.ndarray]:
        if self.curvatures is None:
            return None
        return self.curvatures.detach().cpu().numpy()

    def filter_statistical_outliers(self, nb_neighbors: int = 20, std_ratio: float = 2.0, chunk_size: int = 4096) -> "GPUPointCloud":
        """Statistical outlier removal accelerated on GPU."""
        n = len(self.points)
        if n <= nb_neighbors:
            return self

        k = min(nb_neighbors + 1, n)
        mean_dists = torch.empty(n, dtype=torch.float32, device=self.device)

        for i in range(0, n, chunk_size):
            chunk = self.points[i : i + chunk_size]
            dists = gpu_pairwise_dist(chunk, self.points)
            topk_dists, _ = torch.topk(dists, k, largest=False)
            # Exclude self distance (index 0)
            mean_dists[i : i + chunk_size] = topk_dists[:, 1:].mean(dim=1)

        mu = mean_dists.mean()
        sigma = mean_dists.std()
        threshold = mu + std_ratio * sigma
        mask = mean_dists <= threshold

        filtered = GPUPointCloud(self.points[mask], device=self.device)
        return filtered

    def estimate_normals(self, k_neighbors: int = 30, chunk_size: int = 2048, viewpoint: Tuple[float, float, float] = (0.0, 0.0, 1000.0)) -> Tuple[torch.Tensor, torch.Tensor]:
        """Compute surface normals and curvature using covariance eigen-decomposition on GPU."""
        n = len(self.points)
        k = min(k_neighbors, n)
        normals = torch.empty((n, 3), dtype=torch.float32, device=self.device)
        curvatures = torch.empty(n, dtype=torch.float32, device=self.device)

        for i in range(0, n, chunk_size):
            chunk = self.points[i : i + chunk_size]
            dists = gpu_pairwise_dist(chunk, self.points)
            _, idx = torch.topk(dists, k, largest=False)  # [chunk_len, k]

            # Gather neighbors: [chunk_len, k, 3]
            neighbors = self.points[idx]
            centroids = neighbors.mean(dim=1, keepdim=True)  # [chunk_len, 1, 3]
            shifted = neighbors - centroids  # [chunk_len, k, 3]

            # Batch covariance: [chunk_len, 3, 3]
            cov = torch.bmm(shifted.transpose(1, 2), shifted) / max(1, k - 1)

            # Eigen-decomposition on GPU
            evals, evecs = torch.linalg.eigh(cov)  # evals ascending: evals[:, 0] is smallest

            # Smallest eigenvector is normal
            norm = evecs[:, :, 0]  # [chunk_len, 3]

            # Orient towards viewpoint
            vp = torch.tensor(viewpoint, dtype=torch.float32, device=self.device)
            p_to_vp = vp - centroids.squeeze(1)
            dot = (norm * p_to_vp).sum(dim=1, keepdim=True)
            norm = torch.where(dot < 0, -norm, norm)

            # Curvature = lambda_0 / sum(lambda)
            total_eval = evals.sum(dim=1).clamp(min=1e-8)
            curv = (evals[:, 0] / total_eval).clamp(min=0.0, max=1.0)

            normals[i : i + chunk_size] = norm
            curvatures[i : i + chunk_size] = curv

        self.normals = normals
        self.curvatures = curvatures
        return normals, curvatures

    def voxel_downsample(self, voxel_size: float) -> "GPUPointCloud":
        """Voxel grid downsampling on GPU."""
        if voxel_size <= 0:
            return self
        scaled = torch.floor(self.points / voxel_size).to(torch.int64)
        # Unique integer coordinates
        unique_coords, inverse_indices = torch.unique(scaled, dim=0, return_inverse=True)
        # Fast centroid computation per voxel
        voxel_counts = torch.bincount(inverse_indices, minlength=len(unique_coords)).clamp(min=1).unsqueeze(1)
        downsampled = torch.zeros((len(unique_coords), 3), dtype=torch.float32, device=self.device)
        downsampled.scatter_add_(0, inverse_indices.unsqueeze(1).expand(-1, 3), self.points)
        downsampled = downsampled / voxel_counts

        res = GPUPointCloud(downsampled, device=self.device)
        return res
