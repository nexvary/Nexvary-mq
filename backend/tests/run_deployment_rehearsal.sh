#!/bin/sh
set -eu

cd "$(dirname "$0")/../.."
build_context=$(mktemp -d)
snapshot_volume=
cleanup() {
    if [ -n "$snapshot_volume" ]; then
        docker volume rm "$snapshot_volume" >/dev/null
    fi
    rm -rf -- "$build_context"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$build_context/backend/tests"
cp -R backend/nexvary_mq "$build_context/backend/"
find "$build_context/backend" -type d -name __pycache__ -prune -exec rm -rf {} +
cp backend/tests/Deployment.Dockerfile backend/tests/deployment_rehearsal.py backend/tests/test_*.py "$build_context/backend/tests/"
cp pyproject.toml uv.lock "$build_context/"
image_id_file="$build_context/image-id"
set --
if [ -n "${MQ_BUILD_CA_FILE:-}" ]; then
    set -- --secret "id=build_ca,src=$MQ_BUILD_CA_FILE"
fi
docker build "$@" --iidfile "$image_id_file" -f "$build_context/backend/tests/Deployment.Dockerfile" "$build_context"
image_id=$(cat "$image_id_file")
snapshot_volume=$(docker volume create)

run_phase() {
    docker run --rm --pull never --network none --read-only \
        --security-opt no-new-privileges --cap-drop ALL \
        --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add KILL --cap-add SETUID --cap-add SETGID \
        --tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=64m \
        --mount "type=volume,source=$snapshot_volume,target=/transfer$2" \
        "$image_id" "$1"
}
run_phase source ""
run_phase restore ",readonly"

docker run --rm --pull never --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --tmpfs /tmp:rw,nosuid,nodev,mode=1777,size=64m \
    --entrypoint /opt/nexvary/.venv/bin/python "$image_id" \
    -B -m unittest discover -s backend/tests -p test_gateway_access.py -v
