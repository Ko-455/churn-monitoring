from prometheus_client import CollectorRegistry, Gauge, start_http_server
import os, json, time, subprocess, tempfile, shutil
from pathlib import Path
import requests

def test_alert(bin_dir,config_dir,normal,low,threshold):
    assert low < threshold < normal
    bin_dir=Path(bin_dir).resolve()
    config_dir=Path(config_dir).resolve()
    suffix=".exe" if os.name=="nt" else ""
    exe=bin_dir/("prometheus"+suffix)
    tool=bin_dir/("promtool"+suffix)
    options={"creationflags":subprocess.CREATE_NO_WINDOW} if os.name=="nt" else {}
    check=subprocess.run([str(tool),"check","config","prometheus.yml"],cwd=config_dir,
                         capture_output=True,text=True,encoding="utf8",**options)
    if check.returncode:
        raise RuntimeError(check.stdout+check.stderr)

    registry=CollectorRegistry()
    gauge=Gauge("churn_f1_score","Positive-class F1 on completed labels",registry=registry)
    minimum=Gauge("churn_f1_threshold","Minimum acceptable F1",registry=registry)
    minimum.set(threshold)
    gauge.set(normal)
    http=requests.Session()
    http.trust_env=False
    root="http://127.0.0.1:19360"
    events=[]
    start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="churn_test_") as temp:
        # Используем отдельную базу. Оба порта доступны только на этом компьютере.
        server,thread=start_http_server(19361,addr="127.0.0.1",registry=registry)
        try:
            with open(Path(temp)/"prom.log","w",encoding="utf8") as logfile:
                args=[str(exe),"--config.file=prometheus.yml","--storage.tsdb.path="+str(Path(temp)/"db"),
                      "--web.listen-address=127.0.0.1:19360","--web.enable-lifecycle"]
                proc=subprocess.Popen(args,cwd=config_dir,stdout=logfile,stderr=subprocess.STDOUT,**options)
                def api(path,**params):
                    res=http.get(root+"/api/v1/"+path,params=params,timeout=2)
                    res.raise_for_status()
                    return res.json()["data"]
                def wait_state(state,value,stage):
                    deadline=time.monotonic()+40
                    while time.monotonic()<deadline:
                        if proc.poll() is not None:
                            raise RuntimeError("Prometheus завершился. Проверьте порты 19360 и 19361.")
                        try:
                            series=api("query",query='churn_f1_score{job="churn_model"}')["result"]
                            rules=api("rules",type="alert")["groups"]
                            rule=next(r for group in rules for r in group["rules"] if r["name"]=="ChurnF1Low")
                            actual=float(series[0]["value"][1])
                            if (abs(actual-value)<1e-8 and rule["health"]=="ok"
                                    and rule["state"]==state):
                                events.append({"stage":stage,"seconds":round(time.monotonic()-start,2),
                                               "f1":actual,"threshold":threshold,"state":state,
                                               "rule":rule["name"],"health":rule["health"]})
                                return
                        except (requests.RequestException,IndexError,StopIteration):
                            pass
                        time.sleep(0.2)
                    raise TimeoutError(f"Не получено состояние {state}")
                try:
                    wait_state("inactive",normal,"Контроль")
                    gauge.set(low)
                    wait_state("pending",low,"Дрифт")
                    wait_state("firing",low,"Дрифт сохраняется")
                    gauge.set(normal)
                    wait_state("inactive",normal,"Возврат контроля")
                finally:
                    if proc.poll() is None:
                        if events:
                            try:
                                http.post(root+"/-/quit",timeout=2)
                            except requests.RequestException:
                                pass
                        else:
                            proc.terminate()
                        try:
                            proc.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            proc.terminate()
                            proc.wait(timeout=5)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)
            http.close()
    return events
