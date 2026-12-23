"""Synthetic frame buffers, not a camera SDK. Only aggregate statistics leave this module."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Buffer:
    frame: int
    fmt: str
    stride: int
    data: bytes
    width: int = 4
    height: int = 2


def stats(buf):
    channels = {"Mono8": 1, "RGB888": 3}[buf.fmt]
    valid = buf.width * channels
    if min(buf.width, buf.height) <= 0 or buf.stride < valid or len(buf.data) < buf.height * buf.stride:
        raise ValueError("Invalid layout")
    values = []
    for y in range(buf.height):
        row = buf.data[y * buf.stride:y * buf.stride + valid]
        for i in range(0, valid, channels):
            values.append(sum(row[i:i+channels]) / channels)
    return dict(min=min(values), max=max(values), mean=sum(values)/len(values),
                zero=values.count(0)/len(values), channels=channels, stride=buf.stride)


def sample(number):
    # Small independent checkpoint buffers. Nonzero padding catches stride bugs.
    def pack(fid, fmt, dark):
        rgb = fmt == "RGB888"
        gray = [0]*8 if dark else [0, 16, 32, 64, 128, 160, 192, 208]
        data = bytearray()
        for y in range(2):
            for value in gray[y*4:(y+1)*4]:
                data.extend([value] * (3 if rgb else 1))
            data.extend([255] * (4 if rgb else 2))
        return Buffer(fid, fmt, 16 if rgb else 6, bytes(data))

    return [pack(number, "Mono8", number == 120),
            pack(number, "RGB888", number in (110, 120)),
            pack(number - 1 if number == 140 else number,
                 "RGB888", number in (110, 120, 130, 140))]


CAPTURES = {("CAM-1002", hour, hour*10): sample(hour*10) for hour in range(11, 16)}


def inspect(serial, hour, frame):
    buffers = CAPTURES.get((serial, hour, frame))
    if not buffers or len(buffers) != 3:
        return []
    def result(code, text):
        return [{"id": f"F{frame}", "finding": code, "text": text}]

    if any(buf.frame != frame for buf in buffers):
        return result("unaligned", f"采集、转换、预览的帧号为 {[b.frame for b in buffers]}，不能跨帧比较。")
    try:
        metrics = [stats(buf) for buf in buffers]
    except (ValueError, KeyError):
        return result("invalid_layout", "缓冲区长度、格式或行步长不符合约定。")
    names = ("采集", "转换", "预览回读")
    lines = [f"帧 {frame}，步长单位为字节。"]
    for name, buf, m in zip(names, buffers, metrics):
        lines.append(f"{name} {buf.width}×{buf.height} {buf.fmt} {m['channels']}通道 "
                     f"步长{buf.stride} 范围{m['min']:g}–{m['max']:g} "
                     f"均值{m['mean']:g} 全零像素{m['zero']:.1%}。")
    dark = [m["zero"] == 1 for m in metrics]
    if dark == [True, True, True]:
        code, note = "raw_zero", "采集时已全零，先查原始格式、光源和曝光。"
    elif dark == [False, True, True]:
        code, note = "convert_zero", "转换后首次全零，先查位深转换、行步长和写入目标。"
    elif dark == [False, False, True]:
        code, note = "preview_zero", "预览回读首次全零，先查纹理上传、通道和渲染目标。"
    else:
        code, note = "unresolved", "没有形成连续全零证据，需再核对用户窗口和更多帧。"
    return result(code, " ".join([*lines, note]))
