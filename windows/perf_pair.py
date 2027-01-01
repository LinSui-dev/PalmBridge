"""Local ICE A/B: synthetic video, real DTLS/SCTP, no broker or TURN."""
import asyncio
import statistics
import time
import uuid

from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription, RTCBundlePolicy
from session import add_batch, split_mdns
from smoke import TestDesktop
from stream import install_encoder


async def sample(parallel):
    config = RTCConfiguration(iceServers=[], bundlePolicy=RTCBundlePolicy.MAX_BUNDLE)
    phone, host = RTCPeerConnection(config), RTCPeerConnection(config)
    job = None
    opened = asyncio.Event()
    try:
        rx = phone.addTransceiver("video", direction="recvonly")
        dc = phone.createDataChannel("input")
        dc.on("open", opened.set)
        start = time.monotonic()
        await phone.setLocalDescription(await phone.createOffer())
        # Add an unresolvable candidate while keeping the actual LAN path.
        extra = f"a=candidate:91 1 udp 123 {uuid.uuid4()}.local 3333 typ host\r\n"
        sdp = phone.localDescription.sdp.replace("a=candidate:", extra + "a=candidate:", 1)
        initial, late = split_mdns(sdp) if parallel else (sdp, [])
        await host.setRemoteDescription(RTCSessionDescription(initial, "offer"))
        if late:
            job = asyncio.create_task(add_batch(host, late))
        host.addTrack(TestDesktop())
        await host.setLocalDescription(await host.createAnswer())
        await phone.setRemoteDescription(host.localDescription)
        await asyncio.gather(opened.wait(), rx.receiver.track.recv())
        return round(1000 * (time.monotonic() - start))
    finally:
        if job:
            await asyncio.gather(job, return_exceptions=True)
        await asyncio.gather(phone.close(), host.close())


async def main():
    install_encoder()
    results = [[], []]
    for i in range(30):
        for mode in (i % 2, 1 - i % 2):
            try:
                results[mode].append(await asyncio.wait_for(sample(mode), 6))
            except TimeoutError:
                print("timeout", mode)
        if i in (0, 4, 14, 29):
            print(i+1, [(len(v), statistics.median(v), sorted(v)[int(.95*len(v)-.0001)])
                        if v else None for v in results])


if __name__ == "__main__":
    asyncio.run(main())
