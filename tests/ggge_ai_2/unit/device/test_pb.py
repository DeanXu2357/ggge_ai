from ggge_ai_2.device.pb import device_pb2, device_pb2_grpc


def test_stubs_name_the_service_of_the_contract():
    service = device_pb2.DESCRIPTOR.services_by_name["DeviceService"]
    assert service.full_name == "ggge.device.v1.DeviceService"
    assert hasattr(device_pb2_grpc, "DeviceServiceStub")


def test_a_gesture_request_survives_a_round_trip():
    request = device_pb2.ControlRequest(
        request_id=7,
        gesture=device_pb2.Gesture(tap=device_pb2.Tap(point=device_pb2.Point(x=1, y=2))),
    )
    assert device_pb2.ControlRequest.FromString(request.SerializeToString()) == request
