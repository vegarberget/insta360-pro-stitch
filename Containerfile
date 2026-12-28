# insta360-pro-stitch container — all deps pinned by apt, multi-arch (amd64/arm64)
FROM debian:trixie

RUN apt-get update && apt-get install -y --no-install-recommends \
    darktable \
    hugin-tools \
    enblend \
    libraw-bin \
    imagemagick \
    python3-numpy \
    python3-opencv \
    python3-scipy \
    ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY stitch_insta360.sh i360_phot.py i360_mask.py i360_blend.py qc_pano.py rig6.json phot_calib.pto /opt/insta360/
COPY examples/ /opt/insta360/examples/
RUN chmod +x /opt/insta360/stitch_insta360.sh

# /in = shoot folder (origin_0..5.dng), /out = where the panorama lands
# NOTE: Debian trixie darktable (5.0.x) develops Insta360 Pro DNG as MONOCHROME
# (|B-G|=0) — the container defaults to the dcraw/libraw engine until trixie
# ships darktable >=5.6. Override with -e RAW_ENGINE=darktable on newer bases.
ENV MODE=enblend RAW_ENGINE=dcraw BPP=8 \
    OPT_PTO=/opt/insta360/examples/insta360_pro.geometry.pto \
    STITCHPY=/usr/bin/python3 DTCFG=/tmp/dtconf
ENTRYPOINT ["/bin/bash","-lc","OUT=${OUT:-/out/pano.jpg}; /opt/insta360/stitch_insta360.sh /in \"$OUT\""]
