-- ============================================================================
-- IDD System — PostgreSQL Database Schema with pgvector
-- ============================================================================

-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS btree_gin;

-- ============================================================================
-- SESSIONS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_sessions_created_at ON sessions(created_at);

-- ============================================================================
-- DOCUMENTS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    filename VARCHAR(255) NOT NULL,
    content_type VARCHAR(100),
    file_size INTEGER,
    raw_text TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    UNIQUE(session_id, filename)
);

CREATE INDEX idx_documents_session_id ON documents(session_id);
CREATE INDEX idx_documents_created_at ON documents(created_at);
CREATE INDEX idx_documents_filename_trgm ON documents USING gin (filename gin_trgm_ops);

-- ============================================================================
-- CHUNKS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_chunks_document_id ON chunks(document_id);
CREATE INDEX idx_chunks_session_id ON chunks(session_id);
CREATE INDEX idx_chunks_created_at ON chunks(created_at);

-- ============================================================================
-- EMBEDDINGS TABLE (Vector Store)
-- ============================================================================
CREATE TABLE IF NOT EXISTS embeddings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id UUID NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    embedding vector(1536),
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_embeddings_chunk_id ON embeddings(chunk_id);
CREATE INDEX idx_embeddings_document_id ON embeddings(document_id);
CREATE INDEX idx_embeddings_session_id ON embeddings(session_id);
CREATE INDEX idx_embeddings_vector ON embeddings USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- ============================================================================
-- IDD_CONFIGURATIONS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS idd_configurations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL UNIQUE REFERENCES sessions(id) ON DELETE CASCADE,
    integration_name VARCHAR(255) NOT NULL,
    target_system VARCHAR(255),
    enabled_sections JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_idd_config_session_id ON idd_configurations(session_id);
CREATE INDEX idx_idd_config_integration_name ON idd_configurations(integration_name);

-- ============================================================================
-- IDD_OUTPUTS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS idd_outputs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    configuration_id UUID NOT NULL REFERENCES idd_configurations(id) ON DELETE CASCADE,
    document_content BYTEA,
    filename VARCHAR(255),
    status VARCHAR(50) DEFAULT 'completed',
    error_message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    metadata JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX idx_idd_outputs_session_id ON idd_outputs(session_id);
CREATE INDEX idx_idd_outputs_configuration_id ON idd_outputs(configuration_id);
CREATE INDEX idx_idd_outputs_created_at ON idd_outputs(created_at);

-- ============================================================================
-- GENERATION_PROGRESS TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS generation_progress (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    step VARCHAR(100),
    percentage INTEGER,
    message TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_generation_progress_session_id ON generation_progress(session_id);
CREATE INDEX idx_generation_progress_created_at ON generation_progress(created_at);

-- ============================================================================
-- AUDIT LOG TABLE
-- ============================================================================
CREATE TABLE IF NOT EXISTS audit_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID REFERENCES sessions(id) ON DELETE SET NULL,
    action VARCHAR(100) NOT NULL,
    resource_type VARCHAR(100),
    resource_id UUID,
    details JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_audit_log_session_id ON audit_log(session_id);
CREATE INDEX idx_audit_log_action ON audit_log(action);
CREATE INDEX idx_audit_log_created_at ON audit_log(created_at);

-- ============================================================================
-- CLEANUP FUNCTION FOR OLD SESSIONS
-- ============================================================================
CREATE OR REPLACE FUNCTION cleanup_old_sessions(days_old INTEGER DEFAULT 30)
RETURNS INTEGER AS $$
DECLARE
    deleted_count INTEGER;
BEGIN
    DELETE FROM sessions
    WHERE created_at < NOW() - (days_old || ' days')::INTERVAL;
    
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- VECTOR SIMILARITY SEARCH FUNCTION
-- ============================================================================
CREATE OR REPLACE FUNCTION search_similar_chunks(
    session_id UUID,
    query_embedding vector(1536),
    similarity_threshold FLOAT DEFAULT 0.5,
    limit_results INTEGER DEFAULT 5
)
RETURNS TABLE(
    chunk_id UUID,
    document_id UUID,
    content TEXT,
    similarity_score FLOAT,
    filename VARCHAR(255)
) AS $$
BEGIN
    RETURN QUERY
    SELECT 
        e.chunk_id,
        e.document_id,
        c.content,
        (1 - (e.embedding <=> query_embedding))::FLOAT AS similarity_score,
        d.filename
    FROM embeddings e
    JOIN chunks c ON e.chunk_id = c.id
    JOIN documents d ON e.document_id = d.id
    WHERE e.session_id = session_id
        AND (1 - (e.embedding <=> query_embedding)) > similarity_threshold
    ORDER BY e.embedding <=> query_embedding
    LIMIT limit_results;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- STATISTICS VIEW
-- ============================================================================
CREATE OR REPLACE VIEW session_statistics AS
SELECT 
    s.id AS session_id,
    s.created_at,
    COUNT(DISTINCT d.id) AS document_count,
    COUNT(DISTINCT c.id) AS chunk_count,
    COUNT(DISTINCT e.id) AS embedding_count,
    COALESCE(ic.integration_name, 'Not configured') AS integration_name,
    COALESCE(ic.target_system, 'Not set') AS target_system
FROM sessions s
LEFT JOIN documents d ON s.id = d.session_id
LEFT JOIN chunks c ON s.id = c.session_id
LEFT JOIN embeddings e ON s.id = e.session_id
LEFT JOIN idd_configurations ic ON s.id = ic.session_id
GROUP BY s.id, s.created_at, ic.integration_name, ic.target_system;

-- ============================================================================
-- GRANTS (if using non-admin user)
-- ============================================================================
-- GRANT USAGE ON SCHEMA public TO idd_app;
-- GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO idd_app;
-- GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO idd_app;
-- GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO idd_app;

-- ============================================================================
-- INITIAL DATA (Optional)
-- ============================================================================
-- Insert a test session
INSERT INTO sessions (metadata) 
VALUES ('{"environment":"production","created_by":"setup_script"}')
ON CONFLICT DO NOTHING;

-- ============================================================================
-- VERIFY INSTALLATION
-- ============================================================================
SELECT 
    'PostgreSQL Version' AS check_name,
    version() AS result
UNION ALL
SELECT 
    'pgvector Extension',
    CASE WHEN EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector') 
         THEN 'Installed ✓' 
         ELSE 'NOT INSTALLED' 
    END
UNION ALL
SELECT 
    'Tables Created',
    COUNT(*)::TEXT || ' tables'
FROM information_schema.tables 
WHERE table_schema = 'public'
UNION ALL
SELECT 
    'Indexes Created',
    COUNT(*)::TEXT || ' indexes'
FROM pg_indexes 
WHERE schemaname = 'public';
