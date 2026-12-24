#!/usr/bin/env bash
# aos:kb:sync — exec job from kb@0.10.0, no model in the loop.
# Runs `kb sync --all` every 5 minutes; silent on success, prints the tool's
# output (delivered locally by the scheduler) only when the sync fails.
export AOS_HOME=<KIT>/tests/.sandbox/aos-home
export AOS_AGENT=agent:archiver
export PATH=<KIT>/tests/.sandbox/uv/bin:$PATH
out=$(kb sync --all 2>&1) || { printf '%s\n' "$out"; exit 1; }
