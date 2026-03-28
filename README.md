# RepoAnalysis

Assemblyline service that analyzes git repositories from URLs or git bundles, extracting all files for further analysis by other services.

[![Docker Hub](https://img.shields.io/docker/v/kylemc4321/assemblyline-service-repoanalysis?label=Docker%20Hub)](https://hub.docker.com/r/kylemc4321/assemblyline-service-repoanalysis)

## Supported Input Types

| File Type | Description |
|-----------|-------------|
| `uri/*` | URI files containing git repository URLs (http, https, git, ssh) |
| `code/git/bundle` | Git bundle files created with `git bundle create` |

## File Type Registration

Git bundles are not recognized by Assemblyline by default. You must add a custom file type identification rule.

### Adding the Git Bundle File Type

1. Go to **Administration** > **File Identification** in the Assemblyline UI
2. Add a **Custom Magic label** with the following:

   | Field | Value |
   |-------|-------|
   | Magic Pattern | `^# v[23] git bundle` |
   | File Type | `code/git/bundle` |

   Alternatively, add a **Yara rule**:

   ```yara
   rule git_bundle {
       meta:
           type = "code/git/bundle"
       strings:
           $header_v2 = "# v2 git bundle" ascii
           $header_v3 = "# v3 git bundle" ascii
       condition:
           $header_v2 at 0 or $header_v3 at 0
   }
   ```

3. Save and the file type will be recognized on future submissions

## What Gets Extracted

The service extracts **all files** from the repository, including:

- Source code and configuration files
- `.git/hooks/` - Executable scripts (potential malware vector)
- `.git/objects/` - Git object store
- `.git/config` - Repository configuration (may contain URLs/credentials)

All extracted files are submitted for analysis by other Assemblyline services.

## Building

```bash
docker build -t assemblyline-service-repoanalysis .
```

## Creating Test Samples

### Git Bundle
```bash
cd /path/to/repo
git bundle create repo.bundle --all
```

### URI File
```bash
printf '# Assemblyline URI file\nuri: https://github.com/user/repo.git\n' > repo.uri
```
