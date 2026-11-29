from __future__ import annotations


# Prototype-only HMAC trust key for the explicit "local-test" update channel.
# It proves package integrity during the current local ZIP workflow, but it is
# not a production publishing secret. A production build must replace this
# channel with asymmetric signature verification and an embedded public key.
LOCAL_TEST_UPDATE_KEY = b"personal-file-workbench-local-test-channel-v1"
LOCAL_TEST_UPDATE_CHANNEL = "local-test"
