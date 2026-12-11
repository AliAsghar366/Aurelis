# AURELIS on Vercel + AWS

The web app runs on **Vercel** (https://aurelis-rust.vercel.app). The CloudFormation stack in
`infra/aws/vercel-aws.yaml` adds the AWS services it uses:

| Service | What AURELIS uses it for |
|---|---|
| IAM OIDC + role | Vercel signs in to AWS with a short-lived token on each request. No AWS keys are stored on Vercel. |
| Amazon RDS (PostgreSQL 17) | System of record. TLS is required, and the password lives in Secrets Manager. |
| AWS Secrets Manager | Database password and the Lambda callback secret. |
| Amazon Bedrock (Nova Lite) | Project plans, workflow compilation, assessment narration. Every number is checked against the deterministic result. |
| Amazon EventBridge | Business event bus (`aurelis.app` events). |
| AWS Lambda | Re-evaluates capacity and commitments when an event arrives. |
| Amazon SQS | Dead-letter queue for events that could not be processed. |
| Amazon DynamoDB | Idempotency keys, so a retried event is processed once. |
| Amazon S3 | Encrypted audit-trail exports (Admin → Audit trail → Export to Amazon S3), with 15-minute download links. |
| Amazon CloudWatch | Dashboard of events, Lambda, DLQ and database; an alarm when an event fails. |
| AWS Budgets | Email alert at 50 % of the monthly budget (if an email is given). |

Amazon Cognito handles real sign-up and sign-in. The stack creates the user pool and app client.
Set `AURELIS_COGNITO_CLIENT_ID` (stack output `CognitoClientId`) and `AURELIS_COGNITO_REGION` in Vercel, then redeploy.
Members then verify their email with a code. The demo role switcher keeps working for the demo accounts.

## Connect
1. Deploy the stack in `ap-southeast-2` (Sydney, the region the hackathon account uses). Pass the default VPC and two of its subnets:
   ```
   aws cloudformation deploy --stack-name aurelis --template-file infra/aws/vercel-aws.yaml \
     --capabilities CAPABILITY_IAM --parameter-overrides VpcId=vpc-… SubnetIds=subnet-a,subnet-b
   ```
   This takes about 10 minutes, mostly for RDS.
2. Copy the stack outputs into the Vercel project's **Production** environment variables:
   `AURELIS_AWS_ENABLED=1`, `AURELIS_AWS_REGION=ap-southeast-2`, `AURELIS_AWS_STACK=aurelis`,
   `AURELIS_AWS_ROLE_ARN` (RoleArn), `AURELIS_DB_HOST` (DbHost), `AURELIS_DB_SECRET_ARN` (DbSecretArn),
   `AURELIS_INTERNAL_SECRET_ARN` (InternalSecretArn), `AURELIS_EVENT_BUS` (EventBusName),
   `AURELIS_EXPORT_BUCKET` (ExportBucket), `AURELIS_BEDROCK_MODEL` (BedrockModelId).
   None of these values are secret.
3. Redeploy on Vercel. On the first API request the app seeds the RDS database, guarded by an advisory lock.
   **Features → AWS** then shows each connected service as *Live*.

## Cost for a two-day event
RDS db.t4g.micro (about $0.02/h), a public IPv4 address (about $0.005/h), 2 secrets, and
pay-per-use Lambda, EventBridge, SQS, DynamoDB, S3 and Bedrock come to **about $1–3**, covered by
free-tier credits.

## Remove
Empty the export bucket, then run `aws cloudformation delete-stack --stack-name aurelis`. The database is
deleted without a snapshot. Remove the `AURELIS_*` variables from Vercel to return to the built-in SQLite mode.

**Security note:** Vercel functions have no fixed outbound IPs, so the database accepts connections from any
address. Access still needs the Secrets Manager password over TLS, and only the Vercel production
deployment's role can read that password.

## Using a single AWS service (Amazon Bedrock only)
Each AWS service switches on by its own setting, so Bedrock works alone. On Vercel set:

| Variable | Value |
|---|---|
| `AURELIS_AWS_ENABLED` | `1` |
| `AURELIS_AWS_REGION` | `ap-southeast-2` (Vercel reserves `AWS_REGION`) |
| `AURELIS_AWS_ROLE_ARN` | the `aurelis-vercel` role (IAM trusts the Vercel OIDC token; no keys are stored) |
| `AURELIS_BEDROCK_MODEL` | `apac.amazon.nova-lite-v1:0` |

Without `AURELIS_EVENT_BUS`, business events stay in-process; nothing is sent to EventBridge. Bedrock then writes the project plans,
compiles workflows from plain English, and narrates saved commitment checks (every number is checked against the deterministic result;
if Bedrock is unreachable the built-in text is used). *Features → AWS* shows Amazon Bedrock as **Live**.
