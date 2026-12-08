### Вариант А: «Каскадный рестарт-шторм» (Liveness проверяет внешнюю зависимость)

* **Суть антипаттерна:** Основное приложение (`web-app`, 2 реплики) имеет `livenessProbe`, которая проверяет доступность внешней базы данных (`db`). При кратковременном падении базы Kubernetes начинает перезапускать здоровые поды веб-приложения.
* **Исходный манифест (`broken_manifest.yaml`):**
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: db-service
spec:
  replicas: 1
  selector:
    matchLabels: {app: db}
  template:
    metadata:
      labels: {app: db}
    spec:
      containers:
      - name: db
        image: nginx:alpine
        ports: [{containerPort: 80}]
---
apiVersion: v1
kind: Service
metadata:
  name: db-service
spec:
  selector: {app: db}
  ports: [{port: 80, targetPort: 80}]
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: web-app
spec:
  replicas: 2
  selector:
    matchLabels: {app: probe-demo}
  template:
    metadata:
      labels: {app: probe-demo}
    spec:
      containers:
      - name: app
        image: busybox:1.36
        command: ["sh", "-c", "while true; do echo 'App is running'; sleep 5; done"]
        livenessProbe:
          exec:
            # АНТИПАТТЕРН: Liveness проверяет соседний сервис!
            command: ["wget", "-qO-", "--timeout=2", "http://db-service:80"]
          initialDelaySeconds: 5
          periodSeconds: 5
          failureThreshold: 2

```


* **Инъекция сбоя:** Остановите базу данных: `kubectl scale deploy/db-service --replicas=0`.
* **Ожидаемый эффект:** Обе реплики `web-app` начнут бесконечно перезапускаться (`RESTARTS` растет), хотя сам процесс приложения внутри них абсолютно исправен.
* **Задача на исправление:** Разведите проверки. `livenessProbe` должна проверять только внутреннюю живость самого процесса (например, `pgrep sh` или наличие локального файла здоровья), а проверку зависимости от `db-service` перенесите в `readinessProbe`, чтобы при падении базы поды аккуратно снимались с балансировки без перезапуска.