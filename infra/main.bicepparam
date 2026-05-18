// Bicep parameters for the IsoVis MCP Azure deployment.
//
// Subscription and resource group are CLI arguments, not parameters:
// `az deployment group create -g rg-poc-scus-ipe -f infra/main.bicep -p infra/main.bicepparam`

using './main.bicep'

param location = 'southcentralus'
param codeName = 'isovis'
param appTag = 'IPE'

// Temporary non-corp allowance. Replace/remove before durable production use.
param temporaryDeveloperIp = '209.121.229.90'

param corpCidr = '192.174.72.0/21'

// Existing shared POC resources.
param caeName = 'cae-poc-scus-ipe'
param acrName = 'crpocscusipe'
param miName = 'mid-poc-scus-ipe'

// Bump with release tags.
param imageTag = 'v0.1.0'
