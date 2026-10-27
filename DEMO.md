# City Bank ticket desk: setup and demo script

Files: `app.py`, `requirements.txt`, `Dockerfile`, `docker-stack.yml`

This demo uses one computer running Docker Swarm. The computer is both:

- the **Swarm manager**, which controls the services; and
- the **worker**, which runs the containers.

## Before the presentation

Open PowerShell in this folder:

```powershell
docker swarm init
docker build -t bank-tickets:2.1 .
docker stack deploy -c docker-stack.yml bank
docker stack services bank
```

Run `docker swarm init` only the first time. If Docker says the computer is
already a manager, continue with the next command.

Wait until the services show all requested replicas, for example:

```text
bank_web          3/3
bank_redis        1/1
bank_visualizer   1/1
```

Open:

- App: http://localhost:8000
- Visualizer: http://localhost:8080

The local application image is `bank-tickets:2.1`. It was built from the
Dockerfile and is available on this computer.

## Demo flow

1. Show the Swarm and services:

   ```powershell
   docker node ls
   docker stack services bank
   docker service ps bank_web
   ```

2. In the browser, show that there are three open windows.

3. Click **Take a ticket** several times. Tickets enter the shared queue.
   Each window serves one ticket at a time, and the five-second service delay
   makes the queue visible.

4. Click **Send 30 customers**. Point out:

   - customers waiting in the queue;
   - tickets currently being served; and
   - completed tickets assigned to different windows.

5. Show the stack file and explain:

   ```yaml
   replicas: 3
   ```

   This asks Swarm to run three copies of the web service.

6. Scale up because the queue is long:

   ```powershell
   docker service scale bank_web=6
   docker service ps bank_web
   docker stack services bank
   ```

   The browser should show six windows after the new containers start.

7. Scale down because the queue is gone:

   ```powershell
   docker service scale bank_web=2
   docker stack services bank
   ```

8. Click **Reset everything**. This resets the ticket counter, queue,
   completed-ticket counters, and recent-ticket list to zero.

9. Optional self-healing demonstration. First show the container list:

   ```powershell
   docker ps --filter "name=bank_web"
   ```

   Copy one container ID, then remove that one container:

   ```powershell
   docker rm -f CONTAINER_ID
   docker service ps bank_web
   ```

   Replace `CONTAINER_ID` with the ID you copied. Swarm notices that a
   requested web replica disappeared and starts a replacement.

## Demonstrate a code update

This demonstrates that a running service can be updated without removing the
whole stack.

1. Open `app.py` and change the page heading, for example:

   ```html
   <h1>City Bank express ticket desk</h1>
   ```

2. Build the changed application with a new image tag:

   ```powershell
   docker build -t bank-tickets:2.2 .
   ```

3. Tell only the web service to use the new image:

   ```powershell
   docker service update --image bank-tickets:2.2 bank_web
   ```

4. Watch the rolling update:

   ```powershell
   docker service ps bank_web
   docker stack services bank
   ```

   Refresh http://localhost:8000 and show the changed heading. Redis and the
   visualizer are not updated.

5. If the new version has a problem, roll back only the web service:

   ```powershell
   docker service update --rollback bank_web
   docker service ps bank_web
   ```

   The service returns to the previous image version.

## Change the service time

The stack file contains:

```yaml
SERVICE_TIME_SECONDS: "5"
```

To make each ticket take ten seconds, update only the running web service:

```powershell
docker service update --env-add SERVICE_TIME_SECONDS=10 bank_web
```

To return to five seconds:

```powershell
docker service update --env-add SERVICE_TIME_SECONDS=5 bank_web
```

## Stop everything and run it again

To stop and remove the running stack during the presentation:

```powershell
docker stack rm bank
```

This removes the web, Redis, and visualizer services and their containers. It
does not normally remove the Redis data volume or the local images.

To run the stack again using the already-built `bank-tickets:2.2` image:

```powershell
$env:WEB_IMAGE = "bank-tickets:2.2"
docker stack deploy -c docker-stack.yml bank
docker stack services bank
```

If you did not perform the code-update demonstration, use:

```powershell
$env:WEB_IMAGE = "bank-tickets:2.1"
docker stack deploy -c docker-stack.yml bank
```

Wait for all services to show `N/N`, then refresh the browser.

To stop the stack and start it again with the same image, you can also use:

```powershell
docker stack rm bank
docker stack deploy -c docker-stack.yml bank
```

## Reset the data without stopping the stack

Click **Reset everything** in the browser, or run:

```powershell
curl.exe -X POST http://localhost:8000/api/reset
```

This resets the application data in Redis but leaves all services running.

## Troubleshooting

- Service stuck at `0/N`:

  ```powershell
  docker service ps --no-trunc bank_web
  ```

  Read the full error message.

- Check all services:

  ```powershell
  docker stack services bank
  ```

- Check recent service logs:

  ```powershell
  docker service logs bank_web
  ```

- If port `8000` is busy, change the left side of `8000:5000` in
  `docker-stack.yml`, for example to `8001:5000`, redeploy the stack, and open
  http://localhost:8001.

- If the visualizer fails, skip it and use `docker node ls`,
  `docker service ps`, and `docker stack services` instead.
