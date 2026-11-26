import os
import sys
import webbrowser
import threading
import time

def start_server():
    import uvicorn
    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000, reload=False)

def open_browser():
    time.sleep(1.5)
    print("\n========================================================")
    print("🚀 StressFree BD Copilot v1.0 is running successfully!")
    print("👉 URL: http://localhost:8000")
    print("========================================================\n")
    webbrowser.open("http://localhost:8000")

if __name__ == "__main__":
    # Ensure current directory is in sys.path
    project_dir = os.path.dirname(os.path.abspath(__file__))
    if project_dir not in sys.path:
        sys.path.insert(0, project_dir)

    # Launch browser thread
    threading.Thread(target=open_browser, daemon=True).start()

    # Start FastAPI server
    start_server()
