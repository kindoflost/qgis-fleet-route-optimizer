"""Build dist/fleet_route_optimizer-<version>.zip for plugins.qgis.org.
The zip must contain ONE top-level folder named like the plugin package."""
import configparser, os, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = "fleet_route_optimizer"
cfg = configparser.ConfigParser()
cfg.read(os.path.join(HERE, PKG, "metadata.txt"), encoding="utf-8")
version = cfg["general"]["version"]
os.makedirs(os.path.join(HERE, "dist"), exist_ok=True)
out = os.path.join(HERE, "dist", "%s-%s.zip" % (PKG, version))
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk(os.path.join(HERE, PKG)):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in sorted(files):
            if f.endswith(".pyc"):
                continue
            full = os.path.join(root, f)
            z.write(full, os.path.relpath(full, HERE))
print(out)
