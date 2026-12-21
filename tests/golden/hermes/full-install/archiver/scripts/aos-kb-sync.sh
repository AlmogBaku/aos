#!/usr/bin/env bash
# aos:kb:sync — exec job, no model. Silent on success; prints only when sync needs attention.
export AOS_AGENT=agent:archiver
export AOS_HOME=<KIT>/tests/.sandbox/aos-home
out=$("<KIT>/tests/.sandbox/uv/bin/kb" sync --all 2>&1) || { echo "kb sync needs attention:"; echo "$out"; exit 1; }
