// Existing user-assigned managed identity reference.

@description('Name of the existing user-assigned managed identity.')
param miName string

resource mi 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' existing = {
  name: miName
}

output miId string = mi.id
output miPrincipalId string = mi.properties.principalId
output miClientId string = mi.properties.clientId
output miName string = mi.name
