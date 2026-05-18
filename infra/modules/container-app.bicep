// IsoVis MCP Azure Container App.
//
// Ingress: external HTTPS on container port 8082 with IP allow-list.
// Auth: user-assigned managed identity pulls from shared ACR.

@description('Azure region.')
param location string

@description('MCP short identifier. Drives container app name and image repo name.')
param codeName string

@description('Application tag value.')
param appTag string

@description('Resource ID of the existing Container Apps Environment.')
param caeId string

@description('Resource ID of the user-assigned managed identity.')
param miId string

@description('Client ID of the user-assigned managed identity.')
param miClientId string

@description('ACR login server.')
param acrLoginServer string

@description('Temporary individual public IP, added as /32 ingress allow-list entry.')
param temporaryDeveloperIp string

@description('Corp CIDR for ingress allow-list.')
param corpCidr string

@description('Container image tag for deployment.')
param imageTag string = 'initial'

resource containerApp 'Microsoft.App/containerApps@2026-01-01' = {
  name: 'ca-${codeName}-mcp-poc-scus-ipe'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${miId}': {}
    }
  }
  tags: {
    Application: appTag
  }
  properties: {
    managedEnvironmentId: caeId
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [
        {
          server: acrLoginServer
          identity: miId
        }
      ]
      ingress: {
        external: true
        targetPort: 8082
        transport: 'http'
        allowInsecure: false
        stickySessions: {
          affinity: 'sticky'
        }
        ipSecurityRestrictions: [
          {
            name: 'AllowKiewitCorp'
            action: 'Allow'
            ipAddressRange: corpCidr
            description: 'Kiewit corporate CIDR.'
          }
          {
            name: 'AllowTemporaryDeveloper'
            action: 'Allow'
            ipAddressRange: '${temporaryDeveloperIp}/32'
            description: 'Temporary developer IP allowance.'
          }
        ]
      }
    }
    template: {
      containers: [
        {
          name: 'mcp'
          image: '${acrLoginServer}/${codeName}-mcp:${imageTag}'
          resources: {
            cpu: json('2.0')
            memory: '4.0Gi'
          }
          env: [
            {
              name: 'LOG_LEVEL'
              value: 'INFO'
            }
            {
              name: 'AZURE_CLIENT_ID'
              value: miClientId
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 3
      }
    }
  }
}

output containerAppFqdn string = containerApp.properties.configuration.ingress.fqdn
output containerAppId string = containerApp.id
