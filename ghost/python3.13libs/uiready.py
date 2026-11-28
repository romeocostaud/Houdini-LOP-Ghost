# Pin the saved Ghost cameras again once the UI is ready, and whenever a scene
# is loaded. See ghost/python/ghost/cameras.py.
try:
    from ghost import cameras
    cameras.install_callback()
    cameras.restore()
except Exception:
    pass
