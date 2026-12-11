# Deploy AURELIS on AWS

One script creates everything in your AWS account and gives you a public HTTPS link.
You run it in **AWS CloudShell**, a terminal inside the AWS console that is already signed in to your
account, so no access keys are created, copied or stored anywhere.

## What gets created

| AWS service | Used for |
|---|---|
| Amazon ECS Express Mode (AWS Fargate + load balancer) | Runs the app; gives an HTTPS address |
| Amazon ECR | Stores the app's container image |
| Amazon RDS for PostgreSQL (`db.t4g.micro`) | The database. Private: not reachable from the internet |
| AWS Secrets Manager | Database password and the Lambda callback secret (generated, never typed) |
| Amazon Bedrock (Amazon Nova Lite) | AI drafts: project plans, workflow compiler |
| Amazon EventBridge + AWS Lambda | Business events, e.g. approved leave triggers a capacity review |
| Amazon CloudWatch Logs | App and Lambda logs |
| AWS Budgets (optional) | Email alert if spend passes $5 / $10 |

Estimated cost: **about $5–10 for two days**. Run the teardown afterwards to stop all charges.

## Steps

1. Sign in to the AWS console and pick a region in the top-right corner, e.g. **US East (N. Virginia) us-east-1**.
2. Open **CloudShell** (the `>_` icon in the top bar).
3. Paste:

   ```bash
   git clone -b ccr-404e290b-bon9ag https://github.com/AliAsghar366/Aurelis.git
   cd Aurelis
   bash infra/aws/deploy.sh you@example.com     # the email is optional (budget alert)
   ```

4. Wait 15–20 minutes. The last lines print your live link, e.g. `https://aurelis-xxxx.ecs.us-east-1.on.aws`.
   The first page load can take a minute while the database is filled with starting data.

## Update after code changes

```bash
cd ~/Aurelis && git pull && bash infra/aws/deploy.sh
```

## Remove everything (stops all charges)

```bash
cd ~/Aurelis && bash infra/aws/teardown.sh
```

## If something goes wrong

- **Bedrock warning during deploy** – the app still works and uses its built-in templates.
  Open *Amazon Bedrock → Model access* and enable *Amazon Nova Lite*, then re-run the deploy.
- **Stack failed** – open *CloudFormation → aurelis → Events*, copy the first red line, and share it.
- **Page shows an error right after deploy** – wait two minutes and refresh; the database is being prepared.

## How to show AWS working (for judges)

- *ECS → Clusters → aurelis → Services*: the running service and its HTTPS endpoint.
- *RDS → Databases*: the private PostgreSQL instance.
- Approve a leave request in the app, then *Lambda → aurelis-CapacityFn… → Monitor → View CloudWatch logs*:
  the event processed by Lambda.
- *Automation Studio → Compile workflow* or *CRM → Draft plan*: the result is labelled `bedrock:…`.
