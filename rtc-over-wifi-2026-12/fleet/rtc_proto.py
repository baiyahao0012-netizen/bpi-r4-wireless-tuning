#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unified RTC-over-MAC protocol with the 32-bit trace tag.

Ethernet II:
  0x88B5 video fragment
  0x88B6 question / answer
  0x88B8 ACK
  0x88B7 control (reserved)

After the Ethernet header:
  "RTCP" (4) | ver (1) | type (1) | tag (4) | t_send_ns (8)
The tag is at byte offset 20, which is what mac80211:wifi_dscp reads.

Bodies reuse the old demo structs:
  video   : frame_idx u32 | pts_us u64 | frag_idx u16 | frag_total u16 | plen u16 | JPEG
  question: qid u32 | frame_idx u32 | pts_us u64 | t0_ns u64 | tlen u16 | text
  answer  : qid u32 | seq u32 | flags u8 | t2_ns u64 | tlen u16 | text
  ack     : qid u32 | cum u32 | bitmap u32
"""

import struct

ETH_VIDEO = 0x88B5
ETH_QA = 0x88B6
ETH_CTRL = 0x88B7
ETH_ACK = 0x88B8

MAGIC = b"RTCP"
VER = 1
T_VIDEO = 1
T_QUESTION = 2
T_ANSWER = 3
T_ACK = 4
T_CTRL = 5
T_FRAME_ACK = 6
T_FEC = 7
T_VIDEO_ACK_REQ = 8

RTCP = struct.Struct("!4sBBIQ")  # magic, ver, type, tag, t_send_ns
VI = struct.Struct("!IQHHH")     # frame_idx, pts_us, frag_idx, frag_total, plen
QH = struct.Struct("!IIIQQH")    # qid, stream_id, frame_idx, pts_us, t0_ns, tlen
AH = struct.Struct("!IIIIBHQH")  # qid, stream_id, seq, reply_idx, flags, total_chunks, t2_ns, tlen
ACKH = struct.Struct("!III")     # qid, cum, bitmap
CTRLH = struct.Struct("!IIIHH")   # frame_idx, group_id, last_pkt_id, frag_total, bitmap_len
FRAME_ACKH = struct.Struct("!IQ")  # frame_idx, decode_ns
FECH = struct.Struct("!IHHHH")   # frame_idx, group_idx, start_idx, data_count, payload_len
ACKREQ = struct.Struct("!I")     # frame_idx (client -> gateway bitmap request)
FEC_GROUP = 10

FLAG_FIRST = 1
FLAG_DELTA = 2
FLAG_FINAL = 4

ETH_HDR = 14
HDR = RTCP.size                  # 18
BODY_OFF = ETH_HDR + HDR         # 32
FRAME_MAX = 1500
# Leave headroom for the FEC header (group of up to 10 data fragments).
# rtc_camera_client.py --vid-payload may override this for 2296-byte jumbo
# probes; keep the default at 1400 for the normal 1500-byte path.
VID_PAYLOAD = 1400


def mac(s):
    return bytes.fromhex(s.replace(":", "").replace("-", ""))


def video_tag(frame_idx, frag_idx):
    return ((frame_idx & 0xFFFF) << 16) | (frag_idx & 0xFFFF)


def fec_tag(frame_idx):
    return ((frame_idx & 0xFFFF) << 16) | 0xFFFF


def question_tag(qid):
    return 0x40000000 | (qid & 0x3FFFFFFF)


def answer_tag(qid, seq):
    return 0x80000000 | ((qid & 0xFFF) << 12) | (seq & 0xFFF)


def ack_tag(qid):
    return 0xC0000000 | (qid & 0x3FFFFFFF)


def ctrl_tag(frame_idx):
    return 0xC0000000 | (frame_idx & 0x3FFFFFFF)


def bitmap_has(bitmap, idx):
    """True if the frame-bitmap byte string has bit idx set."""
    if idx < 0:
        return False
    byte = idx // 8
    return byte < len(bitmap) and bool(bitmap[byte] & (1 << (idx % 8)))


def _frame(dst, src, etype, ftype, tag, t_send_ns, body):
    return (dst + src + struct.pack("!H", etype) +
            RTCP.pack(MAGIC, VER, ftype, tag, t_send_ns) + body)


def video_frag(dst, src, tag, frame_idx, pts_us, frag_idx, frag_total, payload,
               t_send_ns=0):
    """Video fragment.  t_send_ns = frame encode wall time (ns since epoch);
    the gateway derives the simulation deadline t_encode + DDL from it."""
    body = VI.pack(frame_idx, pts_us, frag_idx, frag_total, len(payload)) + payload
    return _frame(dst, src, ETH_VIDEO, T_VIDEO, tag, t_send_ns, body)


def fec_packet(dst, src, tag, frame_idx, group_idx, start_idx,
               data_lens, fec_payload):
    """XOR FEC over one group of data fragments (ULPFEC-like, one parity)."""
    lens = struct.pack(f"!{len(data_lens)}H", *data_lens)
    body = FECH.pack(frame_idx, group_idx, start_idx, len(data_lens),
                     len(fec_payload)) + lens + fec_payload
    return _frame(dst, src, ETH_VIDEO, T_FEC, tag, 0, body)


def question(dst, src, tag, qid, frame_idx, pts_us, t0_ns, text,
             stream_id=None):
    tb = text.encode("utf-8")
    stream_id = qid if stream_id is None else stream_id
    body = QH.pack(qid, stream_id, frame_idx, pts_us, t0_ns, len(tb)) + tb
    return _frame(dst, src, ETH_QA, T_QUESTION, tag, t0_ns, body)


def answer(dst, src, tag, qid, seq, flags, t2_ns, text,
           stream_id=None, reply_idx=None, total_chunks=0):
    tb = text.encode("utf-8")
    stream_id = qid if stream_id is None else stream_id
    reply_idx = seq if reply_idx is None else reply_idx
    body = AH.pack(qid, stream_id, seq, reply_idx, flags,
                   total_chunks, t2_ns, len(tb)) + tb
    return _frame(dst, src, ETH_QA, T_ANSWER, tag, t2_ns, body)


def ack(dst, src, tag, qid, cum, bitmap):
    body = ACKH.pack(qid, cum, bitmap)
    return _frame(dst, src, ETH_ACK, T_ACK, tag, 0, body)


def video_ack(dst, src, tag, frame_idx, group_id, last_pkt_id,
              frag_total, bitmap):
    """0x88B7 group bitmap: bit i == fragment i was received by the gateway."""
    if len(bitmap) > 256:
        raise ValueError("frame bitmap too long")
    body = CTRLH.pack(frame_idx, group_id, last_pkt_id,
                      frag_total, len(bitmap)) + bitmap
    return _frame(dst, src, ETH_CTRL, T_CTRL, tag, 0, body)


def frame_ack(dst, src, tag, frame_idx, decode_ns):
    """0x88B7 frame-level ACK after the gateway decoded the access unit."""
    body = FRAME_ACKH.pack(frame_idx, decode_ns)
    return _frame(dst, src, ETH_CTRL, T_FRAME_ACK, tag, 0, body)


def video_ack_req(dst, src, tag, frame_idx):
    """0x88B7 client->gateway PTO: send the current bitmap for this frame."""
    body = ACKREQ.pack(frame_idx)
    return _frame(dst, src, ETH_CTRL, T_VIDEO_ACK_REQ, tag, 0, body)


def parse(raw):
    if len(raw) < BODY_OFF:
        return None
    etype = struct.unpack("!H", raw[12:14])[0]
    if etype not in (ETH_VIDEO, ETH_QA, ETH_ACK, ETH_CTRL):
        return None
    magic, ver, ftype, tag, t_send = RTCP.unpack(raw[ETH_HDR:BODY_OFF])
    if magic != MAGIC or ver != VER:
        return None
    body = raw[BODY_OFF:]

    # The tag class is the reliable discriminator even when A-MSDU/type
    # mixing corrupts the EtherType/type byte of a video fragment.
    tclass = tag & 0xC0000000

    if ftype == T_VIDEO and tclass == 0 and len(body) >= VI.size:
        idx, pts, fi, ft, plen = VI.unpack(body[:VI.size])
        return {"type": "video", "tag": tag, "frame_idx": idx, "pts_us": pts,
                "t_send": t_send,
                "frag_idx": fi, "frag_total": ft,
                "payload": body[VI.size:VI.size + plen]}
    if (ftype == T_FEC and tclass == 0 and etype == ETH_VIDEO
            and len(body) >= FECH.size):
        idx, group, start_idx, dc, plen = FECH.unpack(body[:FECH.size])
        if dc <= 0 or dc > 256 or FECH.size + 2 * dc + plen > len(body):
            return None
        lens = struct.unpack(f"!{dc}H",
                             body[FECH.size:FECH.size + 2 * dc])
        payload = body[FECH.size + 2 * dc:FECH.size + 2 * dc + plen]
        return {"type": "fec", "tag": tag, "frame_idx": idx,
                "group_idx": group, "start_idx": start_idx,
                "t_send": t_send,
                "data_lens": lens, "payload": payload}
    if ftype == T_QUESTION and tclass == 0x40000000 and len(body) >= QH.size:
        qid, stream_id, idx, pts, t0, tlen = QH.unpack(body[:QH.size])
        # Guard against A-MSDU/type-mixed frames being mistaken for questions:
        # real questions are small and use qid 1..1023.
        if qid == 0 or qid > 1024 or tlen > 512 or QH.size + tlen > len(body):
            return None
        txt = body[QH.size:QH.size + tlen].decode("utf-8", "replace")
        return {"type": "question", "tag": tag, "qid": qid,
                "stream_id": stream_id, "frame_idx": idx,
                "pts_us": pts, "t0_ns": t0, "text": txt}
    if ftype == T_ANSWER and tclass == 0x80000000 and len(body) >= AH.size:
        qid, stream_id, seq, reply_idx, flags, total, t2, tlen = \
            AH.unpack(body[:AH.size])
        txt = body[AH.size:AH.size + tlen].decode("utf-8", "replace")
        return {"type": "answer", "tag": tag, "qid": qid,
                "stream_id": stream_id, "seq": seq, "reply_idx": reply_idx,
                "flags": flags, "total_chunks": total, "t2_ns": t2,
                "text": txt}
    if ftype == T_ACK and tclass == 0xC0000000 and len(body) >= ACKH.size:
        qid, cum, bitmap = ACKH.unpack(body[:ACKH.size])
        return {"type": "ack", "tag": tag, "qid": qid, "cum": cum, "bitmap": bitmap}
    if (ftype == T_VIDEO_ACK_REQ and tclass == 0xC0000000
            and etype == ETH_CTRL and len(body) >= ACKREQ.size):
        idx, = ACKREQ.unpack(body[:ACKREQ.size])
        return {"type": "video_ack_req", "tag": tag, "frame_idx": idx}
    if (ftype == T_CTRL and tclass == 0xC0000000 and etype == ETH_CTRL
            and len(body) >= CTRLH.size):
        idx, group_id, last_pkt_id, total, blen = CTRLH.unpack(
            body[:CTRLH.size])
        if blen > 256 or CTRLH.size + blen > len(body) or total <= 0 or total > 2048:
            return None
        return {"type": "video_ack", "tag": tag, "frame_idx": idx,
                "group_id": group_id, "last_pkt_id": last_pkt_id,
                "frag_total": total,
                "bitmap": body[CTRLH.size:CTRLH.size + blen]}
    if (ftype == T_FRAME_ACK and tclass == 0xC0000000 and etype == ETH_CTRL
            and len(body) >= FRAME_ACKH.size):
        idx, decode_ns = FRAME_ACKH.unpack(body[:FRAME_ACKH.size])
        return {"type": "frame_ack", "tag": tag, "frame_idx": idx,
                "decode_ns": decode_ns}
    return None
