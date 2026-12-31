import os,sys,time
os.environ.setdefault("QT_QPA_PLATFORM","offscreen"); os.environ["QTWEBENGINE_DISABLE_SANDBOX"]="1"
from PyQt6.QtCore import *; from PyQt6.QtWidgets import QApplication
QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
a=QApplication(sys.argv[:1])
from copris.view import editor_view as ev; from copris.model import manuscript
import PyQt6.QtWebEngineCore as W
P=W.QWebEnginePage
class Pg(P):
    def javaScriptConsoleMessage(s,l,m,n,src): print("JS",l,m[:500],n,src[-60:],flush=True)
W.QWebEnginePage=Pg
v=ev.EditorView(); v.resize(900,700); v.show()
v.failed.connect(lambda t: print("FAILED",t,flush=True)); v.crashed.connect(lambda: print("CRASHED",flush=True))
t=time.time()
v.bridge.started.connect(lambda: print("ready %.1f"%(time.time()-t),flush=True)); v.bridge.at_page.connect(lambda *x: (print("pages",x,"%.1f"%(time.time()-t),flush=True)))
print(v.open(manuscript.new("T","free"),"A"))
v.web.loadFinished.connect(lambda ok: print("loaded",ok,"%.1f"%(time.time()-t),flush=True))
v.web.page().renderProcessTerminated.connect(lambda *x: print("TERM",x,flush=True))
def tell():
    v.web.page().runJavaScript("[document.readyState,typeof QWebChannel,typeof window.copris,document.scripts.length,location.href].join()",lambda r: print("state",r,"%.1f"%(time.time()-t),flush=True))
q=QTimer(); q.timeout.connect(tell); q.start(5000); QTimer.singleShot(45000,a.quit); a.exec(); os._exit(0)
