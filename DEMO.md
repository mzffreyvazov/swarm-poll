# City Bank ticket desk: setup and demo script

Files: `app.py`, `requirements.txt`, `Dockerfile`, `docker-stack.yml`

## Before the presentation

```bash
docker stack rm poll                   # remove the old stack if it is still running
docker swarm init                      # skip if this machine is already a manager
docker build -t bank-tickets:1.0 .
docker stack deploy -c docker-stack.yml bank
docker stack services bank             # wait until everything shows N/N
```

- App:        http://localhost:8000
- Visualizer: http://localhost:8080

Multi-node cluster: push the image so every node can pull it.

```bash
docker tag bank-tickets:1.0 YOUR_DOCKERHUB_USER/bank-tickets:1.0
docker push YOUR_DOCKERHUB_USER/bank-tickets:1.0
export WEB_IMAGE=YOUR_DOCKERHUB_USER/bank-tickets:1.0
docker stack deploy -c docker-stack.yml bank
```

## Demo flow

1. Show the cluster and the stack:
   `docker node ls`, `docker stack services bank`, `docker service ps bank_web`
2. Browser: "Open windows: 3". Click "Take a ticket" a few times, then "Send 30 customers" and point out the counters rising on different windows.
3. Show the Compose file and explain `replicas: 3`.
4. Scale up, the story is "a long queue, so we open more windows":
   `docker service scale bank_web=6` then `docker service ps bank_web` and `docker stack services bank`.
   Browser: three new windows appear within seconds. Click "Send 30 customers" again.
5. Scale down, "the queue is gone, close windows":
   `docker service scale bank_web=2`. Windows disappear after about 5 seconds.
6. Optional proof that data survives: ticket numbers keep counting, because they live in Redis, not in the web containers.
7. Optional self-healing: `docker ps --filter name=bank_web -q | head -1 | xargs docker rm -f`, then `docker service ps bank_web`.

## Cleanup / reset

```bash
curl -X POST localhost:8000/api/reset
docker stack rm bank
```

## Troubleshooting
- Service stuck at 0/N: `docker service ps --no-trunc bank_web` shows the reason (often the image is missing on that node).
- Apple Silicon: the visualizer image is amd64-only and runs under emulation. If it fails, skip it.
- Port busy: change the left side of `8000:5000` or `8080:8080`.