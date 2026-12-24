#!/usr/bin/env bash
# aos:kb:sync — kb@0.9.0 exec job; no model wakes up.
export AOS_AGENT=agent:archiver
export AOS_HOME=<KIT>/tests/.sandbox/aos-home
exec <KIT>/tests/.sandbox/uv/tools/aos-kb/bin/kb sync --all
