#!/bin/bash
################################################################################
# IDD System — Azure PostgreSQL with pgvector Setup
#
# Creates Azure PostgreSQL Flexible Server with pgvector extension
# and initializes the database schema.
#
# Usage: bash scripts/setup-azure-database.sh
################################################################################

set -e

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Configuration
RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-idd-rg}"
SERVER_NAME="${AZURE_DB_SERVER:-idd-postgres}"
DATABASE_NAME="${AZURE_DB_NAME:-idd_rag}"
ADMIN_USER="${AZURE_DB_ADMIN:-postgres}"
LOCATION="${AZURE_LOCATION:-eastus}"
SKU_NAME="${AZURE_DB_SKU:-Standard_B2s}"
TIER="${AZURE_DB_TIER:-Burstable}"

################################################################################
# UTILITY FUNCTIONS
################################################################################

log_info() {
    echo -e "${BLUE}ℹ${NC} $1"
}

log_success() {
    echo -e "${GREEN}✓${NC} $1"
}

log_error() {
    echo -e "${RED}✗${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

prompt_for_input() {
    local prompt=$1
    local default=$2
    local input
    
    if [ -z "$default" ]; then
        read -p "$(echo -e ${BLUE}ℹ${NC}) $prompt: " input
    else
        read -p "$(echo -e ${BLUE}ℹ${NC}) $prompt [$default]: " input
        input=${input:-$default}
    fi
    
    echo "$input"
}

check_prerequisites() {
    log_info "Checking prerequisites..."
    
    if ! command -v az &> /dev/null; then
        log_error "Azure CLI not found. Install with: brew install azure-cli"
        exit 1
    fi
    
    if ! command -v psql &> /dev/null; then
        log_error "psql not found. Install with: brew install postgresql"
        exit 1
    fi
    
    # Check Azure authentication
    if ! az account show &> /dev/null; then
        log_error "Not authenticated with Azure. Run: az login"
        exit 1
    fi
    
    log_success "Prerequisites check passed"
}

get_user_inputs() {
    log_info "Configuration"
    echo ""
    
    RESOURCE_GROUP=$(prompt_for_input "Resource Group" "$RESOURCE_GROUP")
    SERVER_NAME=$(prompt_for_input "PostgreSQL Server Name" "$SERVER_NAME")
    DATABASE_NAME=$(prompt_for_input "Database Name" "$DATABASE_NAME")
    ADMIN_USER=$(prompt_for_input "Admin Username" "$ADMIN_USER")
    LOCATION=$(prompt_for_input "Azure Region" "$LOCATION")
    
    # Password input
    read -sp "$(echo -e ${BLUE}ℹ${NC}) Admin Password: " ADMIN_PASSWORD
    echo ""
    read -sp "$(echo -e ${BLUE}ℹ${NC}) Confirm Password: " ADMIN_PASSWORD_CONFIRM
    echo ""
    
    if [ "$ADMIN_PASSWORD" != "$ADMIN_PASSWORD_CONFIRM" ]; then
        log_error "Passwords do not match"
        exit 1
    fi
    
    if [ ${#ADMIN_PASSWORD} -lt 8 ]; then
        log_error "Password must be at least 8 characters"
        exit 1
    fi
}

confirm_configuration() {
    echo ""
    echo -e "${YELLOW}════════════════════════════════════════════════════${NC}"
    echo -e "${YELLOW}📋 Configuration Summary${NC}"
    echo -e "${YELLOW}════════════════════════════════════════════════════${NC}"
    echo "Resource Group:    $RESOURCE_GROUP"
    echo "Server Name:       $SERVER_NAME"
    echo "Database Name:     $DATABASE_NAME"
    echo "Admin User:        $ADMIN_USER"
    echo "Region:            $LOCATION"
    echo "SKU:               $SKU_NAME"
    echo -e "${YELLOW}════════════════════════════════════════════════════${NC}"
    echo ""
    
    read -p "$(echo -e ${BLUE}ℹ${NC}) Proceed with these settings? (y/n): " -n 1 -r
    echo ""
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        log_error "Setup cancelled"
        exit 1
    fi
}

create_resource_group() {
    log_info "Creating/checking resource group..."
    
    if az group exists --name "$RESOURCE_GROUP" --query value -o tsv | grep -q "true"; then
        log_success "Resource group '$RESOURCE_GROUP' already exists"
    else
        az group create \
            --name "$RESOURCE_GROUP" \
            --location "$LOCATION"
        log_success "Created resource group '$RESOURCE_GROUP'"
    fi
}

create_postgres_server() {
    log_info "Creating PostgreSQL Flexible Server..."
    
    if az postgres flexible-server show \
        --resource-group "$RESOURCE_GROUP" \
        --name "$SERVER_NAME" &> /dev/null; then
        log_success "PostgreSQL server '$SERVER_NAME' already exists"
    else
        az postgres flexible-server create \
            --resource-group "$RESOURCE_GROUP" \
            --name "$SERVER_NAME" \
            --location "$LOCATION" \
            --admin-user "$ADMIN_USER" \
            --admin-password "$ADMIN_PASSWORD" \
            --sku-name "$SKU_NAME" \
            --tier "$TIER" \
            --storage-size 32 \
            --version 14 \
            --public-access "0.0.0.0" \
            --high-availability Disabled
        log_success "Created PostgreSQL server '$SERVER_NAME'"
    fi
}

create_database() {
    log_info "Creating database..."
    
    if az postgres flexible-server db show \
        --resource-group "$RESOURCE_GROUP" \
        --server-name "$SERVER_NAME" \
        --database-name "$DATABASE_NAME" &> /dev/null; then
        log_success "Database '$DATABASE_NAME' already exists"
    else
        az postgres flexible-server db create \
            --resource-group "$RESOURCE_GROUP" \
            --server-name "$SERVER_NAME" \
            --database-name "$DATABASE_NAME"
        log_success "Created database '$DATABASE_NAME'"
    fi
}

get_server_fqdn() {
    log_info "Getting server FQDN..."
    
    SERVER_FQDN=$(az postgres flexible-server show \
        --resource-group "$RESOURCE_GROUP" \
        --name "$SERVER_NAME" \
        --query "fullyQualifiedDomainName" -o tsv)
    
    if [ -z "$SERVER_FQDN" ]; then
        log_error "Could not retrieve server FQDN"
        exit 1
    fi
    
    log_success "Server FQDN: $SERVER_FQDN"
}

initialize_database() {
    log_info "Initializing database schema..."
    
    # Get the script directory
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SQL_SCRIPT="$SCRIPT_DIR/init-database.sql"
    
    if [ ! -f "$SQL_SCRIPT" ]; then
        log_error "SQL script not found: $SQL_SCRIPT"
        exit 1
    fi
    
    # Execute SQL script
    PGPASSWORD="$ADMIN_PASSWORD" psql \
        -h "$SERVER_FQDN" \
        -U "$ADMIN_USER" \
        -d "$DATABASE_NAME" \
        -f "$SQL_SCRIPT"
    
    log_success "Database schema initialized"
}

generate_connection_string() {
    log_info "Generating connection string..."
    
    CONNECTION_STRING="postgresql://${ADMIN_USER}:${ADMIN_PASSWORD}@${SERVER_FQDN}:5432/${DATABASE_NAME}"
    
    log_success "Connection string generated"
}

display_summary() {
    echo ""
    echo -e "${BLUE}════════════════════════════════════════════════════════${NC}"
    echo -e "${GREEN}✓ AZURE POSTGRESQL SETUP COMPLETE${NC}"
    echo -e "${BLUE}════════════════════════════════════════════════════════${NC}"
    echo ""
    echo "Resource Group:     $RESOURCE_GROUP"
    echo "Server Name:        $SERVER_NAME"
    echo "Server FQDN:        $SERVER_FQDN"
    echo "Database:           $DATABASE_NAME"
    echo "Admin User:         $ADMIN_USER"
    echo "Region:             $LOCATION"
    echo ""
    echo -e "${YELLOW}Connection String:${NC}"
    echo "$CONNECTION_STRING"
    echo ""
    echo -e "${YELLOW}Export to environment:${NC}"
    echo "export DATABASE_URL=\"$CONNECTION_STRING\""
    echo ""
    echo -e "${BLUE}════════════════════════════════════════════════════════${NC}"
}

save_to_env_file() {
    local env_file="$1/.env"
    
    if [ -f "$env_file" ]; then
        log_warning "Backing up .env to .env.backup"
        cp "$env_file" "${env_file}.backup"
    fi
    
    # Update or add DATABASE_URL
    if grep -q "DATABASE_URL=" "$env_file" 2>/dev/null; then
        sed -i.bak "s|DATABASE_URL=.*|DATABASE_URL=$CONNECTION_STRING|" "$env_file"
    else
        echo "DATABASE_URL=$CONNECTION_STRING" >> "$env_file"
    fi
    
    log_success "Updated .env file with connection string"
}

################################################################################
# MAIN EXECUTION
################################################################################

main() {
    echo ""
    echo -e "${BLUE}═══════════════════════════════════════════════════════════${NC}"
    echo -e "${BLUE}  IDD System — Azure PostgreSQL with pgvector Setup${NC}"
    echo -e "${BLUE}═══════════════════════════════════════════════════════════${NC}"
    echo ""
    
    check_prerequisites
    get_user_inputs
    confirm_configuration
    
    echo ""
    log_info "Starting setup process..."
    echo ""
    
    create_resource_group
    create_postgres_server
    create_database
    get_server_fqdn
    initialize_database
    generate_connection_string
    
    display_summary
    
    # Ask to save to env file
    read -p "$(echo -e ${BLUE}ℹ${NC}) Save connection string to idd-backend/.env? (y/n): " -n 1 -r
    echo ""
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
        save_to_env_file "$PROJECT_ROOT/idd-backend"
    fi
    
    echo ""
    echo -e "${GREEN}✓ Setup complete!${NC}"
    echo ""
    echo "Next steps:"
    echo "1. Verify database connection: psql -h $SERVER_FQDN -U $ADMIN_USER -d $DATABASE_NAME"
    echo "2. Deploy container apps: bash scripts/deploy-azure-container-apps.sh"
    echo ""
}

main "$@"
