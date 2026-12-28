# How GitHub signs in to AWS

The daily run uses short-lived AWS credentials (OpenID Connect), so no AWS key is stored.

1. In AWS IAM, add the identity provider `https://token.actions.githubusercontent.com` with
   the audience `sts.amazonaws.com`.
2. Create the role `phx-heat-github` with `trust-policy.json` and `permissions-policy.json`,
   replacing `<ACCOUNT_ID>` and `<BUCKET>`. Only this repo's `main` branch can use the role.
   It can read and add files in one bucket, but not delete them.
3. In the GitHub repo settings, add the secrets `AWS_ROLE_ARN` and `EIA_API_KEY`, and the
   variable `S3_BUCKET`.
4. Upload the live models: `aws s3 cp data/models/ s3://<BUCKET>/models/ --recursive
   --exclude "*" --include "*_live.joblib"`. Do this again after retraining them.

The numbers in the trust policy are GitHub's permanent IDs for the owner and the repo. To see
them for another repo: `gh api repos/OWNER/REPO/actions/oidc/customization/sub`.
