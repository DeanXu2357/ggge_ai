#!/bin/sh
# Generate the Go code and the Python code of the device service contract.
# Needs: uv, and protoc-gen-go and protoc-gen-go-grpc on PATH
# ('go install google.golang.org/protobuf/cmd/protoc-gen-go@latest' and
# 'go install google.golang.org/grpc/cmd/protoc-gen-go-grpc@latest').
set -eu
cd "$(dirname "$0")/.."
PATH="$PATH:$(go env GOPATH)/bin"
export PATH
out=device/gen
mkdir -p "$out"
uvx --from grpcio-tools python -m grpc_tools.protoc \
  -I proto \
  --go_out="$out" --go_opt=paths=source_relative \
  --go-grpc_out="$out" --go-grpc_opt=paths=source_relative \
  proto/ggge/device/v1/device.proto
# The path mapping makes the generated gRPC module import
# 'ggge_ai_2.device.pb.device_pb2', a module inside the package.
uvx --from grpcio-tools python -m grpc_tools.protoc \
  -Iggge_ai_2/device/pb=proto/ggge/device/v1 \
  --python_out=src --pyi_out=src --grpc_python_out=src \
  ggge_ai_2/device/pb/device.proto
