import base64

# 產生一張合法的 512x512 琥珀金色 PNG APP 圖示
import zlib, struct


def make_png(w=512, h=512, color=(245, 158, 11, 255)):
  raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))

  def chunk(tag, data):
    return (
        struct.pack("!I", len(data))
        + tag
        + data
        + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )

  return (
      b"\x89PNG\r\n\x1a\n"
      + chunk(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 6, 0, 0, 0))
      + chunk(b"IDAT", zlib.compress(raw))
      + chunk(b"IEND", b"")
  )


with open("icon.png", "wb") as f:
  f.write(make_png())
print("✅ 已成功產生 icon.png！")
