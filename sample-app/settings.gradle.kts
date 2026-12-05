pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "ResilTraceOfflineNotes"
include(":app")
include(":probe-sdk")
project(":probe-sdk").projectDir = file("../android/probe-sdk")
