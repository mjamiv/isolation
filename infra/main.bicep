// =============================================================================
// main.bicep - top-level orchestrator for IsoVis MCP Azure deployment.
//
// Scope: resource group (`az deployment group create -g rg-poc-scus-ipe ...`).
//
// References EXISTING shared POC resources:
//   - Container Apps Environment
//   - Azure Container Registry
//   - User-assigned managed identity
//
// Creates:
//   - Container App `ca-${codeName}-mcp-poc-scus-ipe`
// =============================================================================

targetScope = 'resourceGroup'

@description('Azure region for new resources. Existing referenced resources live here.')
param location string

@description('Short MCP identifier. Drives child resource names and image repo name.')
param codeName string

@description('Application tag value.')
param appTag string

@description('Temporary individual public IP for Container App ingress allow-list.')
param temporaryDeveloperIp string

@description('Kiewit corporate CIDR for Container App ingress allow-list.')
param corpCidr string

@description('Name of the existing Container Apps Environment.')
param caeName string

@description('Name of the existing Azure Container Registry.')
param acrName string

@description('Name of the existing user-assigned managed identity.')
param miName string

@description('Container image tag to deploy.')
param imageTag string

resource cae 'Microsoft.App/managedEnvironments@2026-01-01' existing = {
  name: caeName
}

module acr 'modules/acr.bicep' = {
  name: 'acr-lookup'
  params: {
    acrName: acrName
  }
}

module mi 'modules/managed-identity.bicep' = {
  name: 'mi-lookup'
  params: {
    miName: miName
  }
}

module containerApp 'modules/container-app.bicep' = {
  name: 'containerapp-deploy'
  params: {
    location: location
    codeName: codeName
    appTag: appTag
    caeId: cae.id
    miId: mi.outputs.miId
    miClientId: mi.outputs.miClientId
    acrLoginServer: acr.outputs.acrLoginServer
    temporaryDeveloperIp: temporaryDeveloperIp
    corpCidr: corpCidr
    imageTag: imageTag
  }
}

output containerAppFqdn string = containerApp.outputs.containerAppFqdn
output mcpUrl string = 'https://${containerApp.outputs.containerAppFqdn}/mcp'
output mcpSseUrl string = 'https://${containerApp.outputs.containerAppFqdn}/sse'
output managedIdentityClientId string = mi.outputs.miClientId
