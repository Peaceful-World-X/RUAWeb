FROM python:3.10-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONNOUSERSITE=1 \
    PIP_NO_CACHE_DIR=1 \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics \
    HOME=/tmp
RUN apt-get update && apt-get install -y --no-install-recommends \
        libegl1 libgl1 libglib2.0-0 libgomp1 libsm6 libudev1 libvulkan1 \
        libx11-6 libxext6 libxi6 libxrandr2 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

# Use one NVIDIA ICD even when the container toolkit also injects one in /etc.
RUN mkdir -p /usr/share/vulkan/icd.d /usr/share/glvnd/egl_vendor.d \
    && echo '{"file_format_version":"1.0.0","ICD":{"library_path":"libGLX_nvidia.so.0","api_version":"1.2.155"}}' \
        > /usr/share/vulkan/icd.d/nvidia_icd.json \
    && echo '{"file_format_version":"1.0.0","ICD":{"library_path":"libEGL_nvidia.so.0"}}' \
        > /usr/share/glvnd/egl_vendor.d/10_nvidia.json

# Only SAPIEN needs the GPU for demo_clean RGB. TOPP-RA builds a C extension.
COPY requirements-twin.txt /tmp/requirements-twin.txt
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && python -m pip install torch==2.4.1 --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install setuptools==80.9.0 wheel==0.45.1 Cython==3.0.12 numpy==1.26.4 \
    && python -m pip install --no-build-isolation --no-deps toppra==0.6.3 \
    && python -m pip install -r /tmp/requirements-twin.txt \
    && python -m pip check \
    && apt-get purge -y --auto-remove build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /twin
USER 1000:1000
RUN python -c "import cv2, gymnasium, h5py, imageio, mplib, open3d, sapien, torch, toppra, trimesh, yaml"
CMD ["python"]
