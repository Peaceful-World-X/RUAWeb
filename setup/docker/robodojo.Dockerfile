# Built by docker/build.sh after the pinned RoboDojo SDK stage.
FROM ruaweb/robodojo-sdk:fbfbbcb

ENV PATH=/opt/conda/envs/RoboDojo/bin:${PATH} \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp/ruaweb
COPY requirements-dojo.txt /tmp/requirements-dojo.txt
RUN python -m pip install --no-cache-dir -r /tmp/requirements-dojo.txt

# docker exec and native run.sh select the same interpreter without conda activate.
ENTRYPOINT []
WORKDIR /workspace
USER 1000:1000
RUN python -c "import aiohttp, curobo, omegaconf, PIL, rtree, shapely; from importlib.util import find_spec; assert find_spec('isaaclab') and find_spec('isaacsim')"
CMD ["bash"]
