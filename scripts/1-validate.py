#
# 1-validate.py
# Validates all player definitions and checks for errors
#
# Input: /src/players
# Output: -
# The script fails with an error message and a non-zero exit code,
# when there are any errors in the input that need attention
#
# Usage: 1-validate.py
#

import dataclasses
import enum
import jsonschema
import os
import pathlib
import sys
import warnings
import json
import copy
from collections import defaultdict

import core
from core import log, error

# ignore jsonschema warnings for now
warnings.filterwarnings("ignore", category=DeprecationWarning)

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "src")
PLAYERS_DIR = os.path.join(SRC_DIR, "players")
SCHEMA_PATH = os.path.join(SRC_DIR, "schemas")
PLAYER_SCHEMA_FILE = os.path.join(SCHEMA_PATH, "player.schema.json")
PLAYER_SCHEMA = core.read_json(PLAYER_SCHEMA_FILE)


class PlayerCategory(enum.Enum):
    MultimediaPlayers = "multimedia-players"
    MusicStreaming = "music-streaming"
    OfflinePlayers = "offline-players"
    PodcastServices = "podcast-services"
    PodcastPlayers = "podcast-players"
    AudiobookServices = "audiobook-services"
    AudiobookPlayers = "audiobook-players"
    RadioPlayers = "radio-players"
    ThirdPartyClients = "third-party-clients"
    VideoPlayers = "video-players"
    VideoSharing = "video-sharing"
    CloudPlayers = "cloud-players"
    MusicArchives = "music-archives"
    Miscellaneous = "miscellaneous"
    Browsers = "browsers"


class ContentType(enum.Enum):
    Audio = "audio"
    AudioMusic = "audio_music"
    AudioPodcast = "audio_podcast"
    AudioAudiobook = "audio_audiobook"
    AudioRadio = "audio_radio"
    Video = "video"
    VideoStream = "video_stream"
    VideoMovie = "video_movie"
    VideoShow = "video_show"


class SourceName(enum.Enum):
    LIN_MPRIS = "lin_mpris"
    WIN_SMTC = "win_smtc"
    MAC_BUNDLE = "mac_bundle"
    WEB_DOMAIN = "web_domain"


NON_IDENTIFYING_SOURCE_KEYS = ["caveat", "caveats"]
SOURCE_NAME_TO_IDENTIFIER_KEY = {
    SourceName.WIN_SMTC.value: "app_user_model_id",
    SourceName.MAC_BUNDLE.value: "bundle_id",
    SourceName.LIN_MPRIS.value: "service",
    SourceName.WEB_DOMAIN.value: "domain",
}


@dataclasses.dataclass
class ValidationTarget:
    path: str
    category_from_directory: str
    id_from_filename: str
    content: dict

    @property
    def short_path(self) -> str:
        directory = os.path.basename(os.path.dirname(self.path))
        return os.path.join(directory, os.path.basename(self.path))

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)


def get_targets(root: str) -> dict[str, ValidationTarget]:
    for path in pathlib.Path(root).rglob("*.yml"):
        path = path.relative_to(root)
        error(f"YAML definitions must end with the .yaml extension: {path}")
    targets: dict[str, ValidationTarget] = {}
    for path in pathlib.Path(root).rglob("*.yaml"):
        relative_path = path.relative_to(root)
        directory = os.path.dirname(relative_path)
        if len(directory) == 0:
            error(f"YAML definitions must be in a subdirectory: {relative_path}")
        if len(os.path.dirname(directory)) > 0:
            error(f"Nested directories are not allowed: {relative_path}")
        target_path = path.resolve()
        target = ValidationTarget(
            path=target_path,
            category_from_directory=directory,
            id_from_filename=path.stem,
            content=core.read_yaml(target_path),
        )
        if target.id_from_filename in targets:
            other_path = targets[target.id_from_filename].path
            other_relative_path = pathlib.Path(other_path).relative_to(root)
            error(f"Duplicate ID: {relative_path} and {other_relative_path}")
        targets[target.id_from_filename] = target
    return targets


def validate_target(target: ValidationTarget):
    if target.category_from_directory not in [c.value for c in PlayerCategory]:
        message = f"{target.category_from_directory} for {target.short_path}"
        error(f"Player category not recognized: {message}")
    validate_target_schema(target, PLAYER_SCHEMA)
    if target.content["id"] != target.id_from_filename:
        a = f'"{target.content["id"]}"'
        b = f'"{target.id_from_filename}" in {target.short_path}'
        error(f"Mismatching player ID: {a} and {b}")
    validate_target_category_invariants(target)


def validate_target_schema(target: ValidationTarget, schema: any):
    try:
        jsonschema.validate(
            instance=target.content,
            schema=schema,
            resolver=jsonschema.RefResolver(
                base_uri=f"{pathlib.Path(SCHEMA_PATH).as_uri()}/",
                referrer=PLAYER_SCHEMA,
            ),
        )
    except jsonschema.ValidationError as e:
        error(f"Schema validation error:\n\nFile {target.path}:\n\n{e}")


def category_error(target: ValidationTarget, e: str):
    error(f'Category "{target.category_from_directory}": {e}')


def require_content_types(
    target: ValidationTarget, content_types: list[ContentType], strict: bool
):
    player = target.id_from_filename
    for content_type in content_types:
        if content_type.value not in target.content["content"]:
            category_error(
                target,
                f'The "content" attribute for "{player}" must contain '
                f'"{content_type.value}"',
            )
    if strict and len(target.content["content"]) > len(content_types):
        category_error(
            target,
            f'The "content" attribute for "{player}" may only contain '
            + ", ".join(content_type.value for content_type in content_types),
        )


def validate_target_category_invariants(target: ValidationTarget):
    player = target.id_from_filename
    category = target.category_from_directory

    def local_category_error(e):
        return category_error(target, e)

    if category == PlayerCategory.MultimediaPlayers.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
    elif category == PlayerCategory.MusicStreaming.value:
        if target.content["attributes"]["service"] != True:
            local_category_error(f'The "service" attribute for "{player}" must be true')
        if target.content["attributes"]["pure"] != True:
            # Streaming services usually only stream music and nothing else
            local_category_error(f'The "pure" attribute for "{player}" must be true')
    elif category == PlayerCategory.OfflinePlayers.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
    elif category == PlayerCategory.PodcastServices.value:
        if target.content["attributes"]["service"] != True:
            local_category_error(f'The "service" attribute for "{player}" must be true')
        if target.content["attributes"]["pure"] != True:
            # Podcast services usually only stream podcasts and nothing else
            local_category_error(f'The "pure" attribute for "{player}" must be true')
        require_content_types(
            target, [ContentType.Audio, ContentType.AudioPodcast], True
        )
    elif category == PlayerCategory.PodcastPlayers.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
        if target.content["attributes"]["pure"] != True:
            # Podcast players specifically usually only stream podcasts and nothing else
            local_category_error(f'The "pure" attribute for "{player}" must be true')
        require_content_types(
            target, [ContentType.Audio, ContentType.AudioPodcast], True
        )
    elif category == PlayerCategory.AudiobookServices.value:
        if target.content["attributes"]["service"] != True:
            local_category_error(f'The "service" attribute for "{player}" must be true')
        if target.content["attributes"]["pure"] != True:
            # Audiobook services usually only stream audiobooks and nothing else
            local_category_error(f'The "pure" attribute for "{player}" must be true')
        require_content_types(
            target, [ContentType.Audio, ContentType.AudioAudiobook], True
        )
    elif category == PlayerCategory.RadioPlayers.value:
        if target.content["attributes"]["pure"] != False:
            # Radio names can contain someone's home town or area of residence
            local_category_error(f'The "pure" attribute for "{player}" must be false')
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
        require_content_types(
            target, [ContentType.Audio, ContentType.AudioRadio], False
        )
    elif category == PlayerCategory.ThirdPartyClients.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
        if "represents" not in target.content:
            local_category_error(
                f'Player "{player}" must have the "represents" attribute'
            )
    elif category == PlayerCategory.VideoPlayers.value:
        if ContentType.Video.value not in target.content["content"]:
            local_category_error(
                f'The "content" attribute for "{player}" must contain '
                f'"{ContentType.Video.value}"'
            )
    elif category == PlayerCategory.VideoSharing.value:
        if target.content["attributes"]["service"] != True:
            local_category_error(f'The "service" attribute for "{player}" must be true')
        if ContentType.Video.value not in target.content["content"]:
            local_category_error(
                f'The "content" attribute for "{player}" must contain '
                f'"{ContentType.Video.value}"'
            )
    elif category == PlayerCategory.CloudPlayers.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
    elif category == PlayerCategory.MusicArchives.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
    elif category == PlayerCategory.AudiobookPlayers.value:
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
        if target.content["attributes"]["pure"] != True:
            # Audiobook players specifically usually only play audiobooks and nothing else
            local_category_error(f'The "pure" attribute for "{player}" must be true')
        require_content_types(
            target, [ContentType.Audio, ContentType.AudioAudiobook], True
        )

    if category == PlayerCategory.Browsers.value:
        if "browser" not in target.content["attributes"]:
            local_category_error(f'The "browser" attribute for "{player}" must be set')
        if target.content["attributes"]["browser"] != True:
            local_category_error(
                f'The "browser" attribute for "{player}" must be false'
            )
        if ContentType.Audio.value not in target.content["content"]:
            local_category_error(
                f'The "content" attribute for "{player}" must contain '
                f'"{ContentType.Audio.value}"'
            )
        if ContentType.Video.value not in target.content["content"]:
            local_category_error(
                f'The "content" attribute for "{player}" must contain '
                f'"{ContentType.Video.value}"'
            )
        if target.content["attributes"]["pure"] != False:
            local_category_error(f'The "pure" attribute for "{player}" must be false')
        if target.content["attributes"]["service"] != False:
            local_category_error(
                f'The "service" attribute for "{player}" must be false'
            )
    else:
        if (
            "browser" in target.content["attributes"]
            and target.content["attributes"]["browser"] != False
        ):
            local_category_error(
                f'The "browser" attribute for "{player}" must be false'
            )


def validate_cross_target_invariants(targets: dict[str, ValidationTarget]):
    discord_application_ids = dict()
    fluxer_emoji_ids = dict()
    source_platform_ids = defaultdict(dict)
    source_platform_ids_primary = defaultdict(dict)
    app_user_model_id_case_keys = dict()
    for player_id, target in targets.items():
        if "represents" in target.content:
            for other_id in target.content["represents"]:
                if other_id == player_id:
                    error(f'Player "{player_id}" may not represent itself')
                if other_id not in targets:
                    error(
                        f'Player "{player_id}" represents non-existent player "{other_id}"'
                    )

                # FIXME Allow nested "represents" relationships for now.
                # These should not be allowed in theory, but nested relationships
                # are needed for placeholders to be accepted. Music Presence
                # currently does not read these recursively, so it's okay for now.
                # They should never be read recursively.

                # other = targets[other_id]
                # if "represents" in other.content:
                #     error(
                #         f'Player "{player_id}" cannot represent "{other_id}" '
                #         f'because "{other_id}" already represents other players'
                #     )
        if (
            "extra" in target.content
            and "discord_application_id" in target.content["extra"]
        ):
            discord_application_id = target.content["extra"]["discord_application_id"]
            if discord_application_id in discord_application_ids:
                error(
                    f'Player "{player_id}" has a Discord application ID that is already '
                    f'used by "{discord_application_ids[discord_application_id]}"'
                )
            discord_application_ids[discord_application_id] = player_id
        if "extra" in target.content and "fluxer_emoji_id" in target.content["extra"]:
            fluxer_emoji_id = target.content["extra"]["fluxer_emoji_id"]
            if fluxer_emoji_id in fluxer_emoji_ids:
                error(
                    f'Player "{player_id}" has a Fluxer eomji ID that is already '
                    f'used by "{fluxer_emoji_ids[fluxer_emoji_id]}"'
                )
            fluxer_emoji_ids[fluxer_emoji_id] = player_id
        missing_caveats = set()
        if "caveats" in target.content:
            for caveat in target.content["caveats"]:
                missing_caveats.add(caveat)
        if "sources" in target.content:
            # TODO Move this to a different method later
            for source_name, source_definitions in target.content["sources"].items():
                for source_definition in source_definitions:
                    has_multiple_identifying_keys = False
                    if isinstance(source_definition, dict):
                        caveats = []
                        if "caveat" in source_definition:
                            caveats.append(source_definition["caveat"])
                        elif "caveats" in source_definition:
                            caveats.extend(source_definition["caveats"])
                        for caveat in caveats:
                            if (
                                not "caveats" in target.content
                                or not caveat in target.content["caveats"]
                            ):
                                error(
                                    f'Missing caveat definition with player "{player_id}" '
                                    f'for caveat "{caveat}"'
                                )
                            if caveat in missing_caveats:
                                missing_caveats.remove(caveat)
                        identifier_key = SOURCE_NAME_TO_IDENTIFIER_KEY.get(source_name)
                        if identifier_key is None:
                            error(
                                f'Missing identifier key with player "{player_id}" '
                                f"for source name: {source_name}"
                            )
                        if not identifier_key in source_definition:
                            error(
                                f'Player "{player_id}" for platform "{source_name}" '
                                f'is missing key "{identifier_key}": {source_definition}'
                            )
                        identifying_keys = copy.deepcopy(source_definition)
                        for key in NON_IDENTIFYING_SOURCE_KEYS:
                            if key in identifying_keys:
                                del identifying_keys[key]
                        has_multiple_identifying_keys = len(identifying_keys) > 1
                        source_matcher = json.dumps(
                            identifying_keys, sort_keys=True, separators=(",", ":")
                        )
                        source_matcher_primary = source_definition[identifier_key]
                    elif isinstance(source_definition, str):
                        source_matcher = json.dumps(
                            source_definition, sort_keys=True, separators=(",", ":")
                        )
                        source_matcher_primary = source_definition
                    else:
                        error(
                            f"Source definition must be a dictionary or string: "
                            f"{source_definition} ({type(source_definition)})"
                        )
                    if source_matcher in source_platform_ids[source_name]:
                        error(
                            f'Player "{player_id}" has duplicate source matcher '
                            f"{json.dumps(source_definition, sort_keys=True, separators=(',', ':'))} "
                            f'for platform "{source_name}" that is already used '
                            f'by player "{source_platform_ids[source_name][source_matcher]}"'
                        )
                    if (
                        not has_multiple_identifying_keys
                        and source_matcher_primary
                        in source_platform_ids_primary[source_name]
                        and source_platform_ids_primary[source_name][
                            source_matcher_primary
                        ][0]
                    ) or (
                        has_multiple_identifying_keys
                        and source_matcher_primary
                        in source_platform_ids_primary[source_name]
                        and not source_platform_ids_primary[source_name][
                            source_matcher_primary
                        ][0]
                    ):
                        p1, p2 = (
                            player_id,
                            source_platform_ids_primary[source_name][
                                source_matcher_primary
                            ][1],
                        )
                        if has_multiple_identifying_keys:
                            p1, p2 = p2, p1
                        error(
                            f'Primary source matcher "{source_matcher_primary}" '
                            f'cannot be used without other identifying keys by player "{p1}" '
                            f"because it's already used with other identifying keys "
                            f'by player "{p2}"'
                        )
                    if source_name == SourceName.WIN_SMTC.value:
                        # The uppercase and lowercase variants of the text after
                        # "!" are generated by 3-players.py, so list only one.
                        matcher = json.loads(source_matcher)
                        lowered = core.app_user_model_id_case_key(
                            source_matcher_primary
                        )
                        if lowered.endswith(
                            "!app"
                        ) and not source_matcher_primary.endswith("!App"):
                            error(
                                f'Player "{player_id}" lists "{source_matcher_primary}", '
                                f'which contains an invalid capitalization of "App". '
                                f'Use "App" after the "!" symbol'
                            )
                        if isinstance(matcher, dict):
                            matcher["app_user_model_id"] = lowered
                        else:
                            matcher = lowered
                        case_key = json.dumps(matcher, sort_keys=True)
                        if case_key in app_user_model_id_case_keys:
                            error(
                                f'Player "{player_id}" lists "{source_matcher_primary}", '
                                f"a capitalization variant of an identifier of player "
                                f'"{app_user_model_id_case_keys[case_key]}". '
                                f'List only one variant of the text after "!"'
                            )
                        app_user_model_id_case_keys[case_key] = player_id
                    source_platform_ids[source_name][source_matcher] = player_id
                    source_platform_ids_primary[source_name][source_matcher_primary] = (
                        has_multiple_identifying_keys,
                        player_id,
                    )
        if len(missing_caveats) > 0:
            error(
                f"The following caveats were not referenced by any sources of "
                f'player "{player_id}": {', '.join(map(lambda c: f'"{c}"', missing_caveats))}'
            )


def validate_targets(targets: dict[str, ValidationTarget]):
    for player_id, target in targets.items():
        assert player_id == target.id_from_filename
        validate_target(target)
    validate_cross_target_invariants(targets)


def validate(root: str):
    log(f"Validating YAML definitions in {root}")
    with core.timed() as timer:
        try:
            targets = get_targets(root)
            validate_targets(targets)
        except core.ValidationError as e:
            print(f"ERROR {e}", file=sys.stderr)
            log(f"Took {timer.elapsed()}")
            exit(-1)
        elapsed = timer.elapsed()
    log(f"Validated {len(targets)} players in {elapsed}")


if __name__ == "__main__":
    validate(PLAYERS_DIR)
