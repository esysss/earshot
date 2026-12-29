import os
import tempfile

os.environ["EARSHOT_DATA_DIR"] = tempfile.mkdtemp()   # tests never touch the real library
